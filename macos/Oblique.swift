import AppKit
import UniformTypeIdentifiers
import WebKit

/// The page handles its own keys, so an unhandled one should not beep.
final class Window: NSWindow {
    override func noResponder(for selector: Selector) {
        if selector != #selector(keyDown(with:)) { super.noResponder(for: selector) }
    }
}

/// Covers the page whenever there is no show to see, so the window is never blank.
final class StatusView: NSView {
    let title = NSTextField(wrappingLabelWithString: "")
    let detail = NSTextField(wrappingLabelWithString: "")
    let spinner = NSProgressIndicator()
    let buttons = NSStackView()

    init(background: NSColor, target: AnyObject, play: Selector, logs: Selector) {
        super.init(frame: .zero)
        wantsLayer = true
        layer!.backgroundColor = background.cgColor
        spinner.style = .spinning
        title.font = .systemFont(ofSize: 20, weight: .semibold)
        detail.textColor = .secondaryLabelColor
        detail.isSelectable = true
        for label in [title, detail] {
            label.alignment = .center
            label.widthAnchor.constraint(lessThanOrEqualToConstant: 560).isActive = true
        }
        let again = NSButton(title: "Try Again", target: target, action: play)
        again.keyEquivalent = "\r"
        buttons.setViews([NSButton(title: "Show Logs", target: target, action: logs), again], in: .center)
        let stack = NSStackView(views: [spinner, title, detail, buttons])
        stack.orientation = .vertical
        stack.spacing = 14
        stack.translatesAutoresizingMaskIntoConstraints = false
        addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: centerYAnchor),
        ])
    }

    required init?(coder: NSCoder) { fatalError() }

    func show(_ title: String, _ detail: String = "", working: Bool = false, failed: Bool = false) {
        self.title.stringValue = title
        self.detail.stringValue = detail
        spinner.isHidden = !working
        working ? spinner.startAnimation(nil) : spinner.stopAnimation(nil)
        buttons.isHidden = !failed
        isHidden = false
    }
}

/// One `oblique path` process. Closing its input ends it.
final class Show {
    let process = Process()
    let input = Pipe()
    let output = Pipe()
    var heard = ""
    var opened = false
    var stopping = false

    func stop() {
        if stopping { return }
        stopping = true
        try? input.fileHandleForWriting.close()
        DispatchQueue.main.asyncAfter(deadline: .now() + 8) { [process] in
            if process.isRunning { kill(process.processIdentifier, SIGKILL) }
        }
    }
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuDelegate, NSToolbarDelegate,
    WKNavigationDelegate, WKUIDelegate
{
    let home = FileManager.default.homeDirectoryForCurrentUser
    let project = URL(fileURLWithPath: Bundle.main.object(forInfoDictionaryKey: "ObliqueProject") as! String)
    lazy var support = home.appendingPathComponent("Library/Application Support/Oblique App")
    lazy var logs = home.appendingPathComponent("Library/Logs/Oblique")
    lazy var showLog = logs.appendingPathComponent("show.log")
    let background = NSColor(red: 0x0d / 255, green: 0x0c / 255, blue: 0x0a / 255, alpha: 1)

    var show: Show?
    var playNext = false  // once the show before has ended
    var afterStop: (() -> Void)?
    var updating = false
    var activity: NSObjectProtocol?

    /// A module path below the project, or the path of a file.
    var patch: String {
        get { UserDefaults.standard.string(forKey: "patch") ?? "projects.studies.shore" }
        set { UserDefaults.standard.set(newValue, forKey: "patch") }
    }
    /// What `oblique path --audio` takes.
    var sound: String {
        get { UserDefaults.standard.string(forKey: "sound") ?? "patch" }
        set { UserDefaults.standard.set(newValue, forKey: "sound") }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)
        pictureSignal.resume()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        fillMenus()
        play()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }
    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ app: NSApplication) -> NSApplication.TerminateReply {
        if updating {
            NSSound.beep()
            return .terminateCancel
        }
        guard let show else { return .terminateNow }
        playNext = false
        afterStop = { NSApp.reply(toApplicationShouldTerminate: true) }
        show.stop()
        return .terminateLater
    }

    // MARK: The show

    @objc func play() {
        if updating { return }
        status.show("Starting \(name(of: patch))…", working: true)
        playNext = true
        if let show { show.stop() } else { start() }
        updateToolbar()
    }

    @objc func stop() {
        if updating { return }
        playNext = false
        show?.stop()
        status.show("Stopped", "Press Play, or choose another patch.")
        page.loadHTMLString("", baseURL: nil)
        updateToolbar()
    }

    @objc func playOrStop() { playNext || (show.map { !$0.stopping } ?? false) ? stop() : play() }

    func start() {
        playNext = false
        let python = support.appendingPathComponent("venv/bin/python")
        guard FileManager.default.isExecutableFile(atPath: python.path) else {
            return fail("Oblique is not fully installed.", "Run macos/build.sh in \(project.path).")
        }
        let show = Show()
        let process = show.process
        process.executableURL = python
        process.arguments = [project.appendingPathComponent("macos/play.py").path, patch, "--audio", sound]
        process.currentDirectoryURL = project
        process.environment = ProcessInfo.processInfo.environment.merging([
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "PYTHONPATH": project.path,
            "PYTHONPYCACHEPREFIX": support.appendingPathComponent("pycache").path,
            "PYTHONUNBUFFERED": "1",
        ]) { $1 }
        FileManager.default.createFile(atPath: showLog.path, contents: nil)  // each show has a log of its own
        process.standardInput = show.input
        process.standardOutput = show.output
        process.standardError = try? FileHandle(forWritingTo: showLog)
        show.output.fileHandleForReading.readabilityHandler = { handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil }
            DispatchQueue.main.async { self.hear(String(decoding: data, as: UTF8.self), from: show) }
        }
        process.terminationHandler = { _ in DispatchQueue.main.async { self.ended(show) } }
        do { try process.run() } catch { return fail("Oblique could not start.", error.localizedDescription) }
        self.show = show
        activity = ProcessInfo.processInfo.beginActivity(
            options: [.userInitiated, .idleDisplaySleepDisabled, .latencyCritical], reason: "A patch is playing")
        updateToolbar()
        DispatchQueue.main.asyncAfter(deadline: .now() + 5) {
            guard self.show === show, !show.opened, !show.stopping else { return }
            self.status.show(
                "Starting \(self.name(of: self.patch))…",
                "The first start takes longest. If macOS asks whether Oblique may use your Documents folder, allow it.",
                working: true)
        }
    }

    /// The show prints the address of its page once it plays.
    func hear(_ text: String, from show: Show) {
        show.heard += text
        let lines = show.heard.split(separator: "\n", omittingEmptySubsequences: false).dropLast()  // whole ones
        guard !show.opened, !show.stopping, show === self.show,
            let word = lines.joined(separator: " ").split(separator: " ").first(where: { $0.hasPrefix("http://") }),
            let url = URL(string: String(word))
        else { return }
        show.opened = true
        page.load(URLRequest(url: url))
    }

    func ended(_ show: Show) {
        guard show === self.show else { return }
        self.show = nil
        activity.map(ProcessInfo.processInfo.endActivity)
        activity = nil
        updateToolbar()
        if let afterStop {
            self.afterStop = nil
            return afterStop()
        }
        if playNext { return start() }
        if !show.stopping {
            fail(show.opened ? "The show stopped by itself." : "\(name(of: patch)) could not start.", lastWords())
        }
    }

    func fail(_ title: String, _ detail: String) {
        status.show(title, detail, failed: true)
        updateToolbar()
    }

    func lastWords() -> String {
        let text = (try? String(contentsOf: showLog, encoding: .utf8)) ?? ""
        let lines = text.split(separator: "\n").suffix(4).joined(separator: "\n")
        return lines.isEmpty ? "The log does not say why." : String(lines.suffix(600))
    }

    // MARK: Update

    @objc func update() {
        if updating { return }
        playNext = false
        status.show("Updating Oblique…", "It opens again when it is done.", working: true)
        updating = true
        updateToolbar()
        if let show {
            afterStop = runUpdate
            show.stop()
        } else {
            runUpdate()
        }
    }

    func runUpdate() {
        let process = Process()
        process.executableURL = project.appendingPathComponent("macos/build.sh")
        process.arguments = ["update"]
        FileManager.default.createFile(atPath: showLog.path, contents: nil)
        let log = try? FileHandle(forWritingTo: showLog)
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = log
        process.standardError = log
        process.terminationHandler = { done in
            DispatchQueue.main.async {
                self.updating = false
                self.updateToolbar()
                if done.terminationStatus == 0 { return self.openAgain() }
                self.fail("Oblique could not be updated.", self.lastWords())
            }
        }
        do { try process.run() } catch {
            updating = false
            fail("Oblique could not be updated.", error.localizedDescription)
        }
    }

    func openAgain() {
        let waiter = Process()
        waiter.executableURL = URL(fileURLWithPath: "/bin/sh")
        waiter.arguments = [
            "-c", "while kill -0 \"$1\" 2>/dev/null; do sleep 0.2; done; open \"$2\"", "sh",
            String(ProcessInfo.processInfo.processIdentifier), Bundle.main.bundlePath,
        ]
        try? waiter.run()
        NSApp.terminate(nil)
    }

    // MARK: Choosing

    lazy var patches: NSPopUpButton = popUp("The patch that plays")
    lazy var sounds: NSPopUpButton = popUp("The sound it plays to")
    lazy var playButton: NSButton = {
        let button = NSButton(title: "Stop", target: self, action: #selector(playOrStop))
        button.bezelStyle = .toolbar
        button.widthAnchor.constraint(greaterThanOrEqualToConstant: 60).isActive = true
        return button
    }()

    func popUp(_ help: String) -> NSPopUpButton {
        let button = NSPopUpButton()
        button.bezelStyle = .toolbar
        button.toolTip = help
        button.setAccessibilityLabel(help)
        button.menu!.delegate = self
        button.menu!.autoenablesItems = false
        return button
    }

    /// Files come and go while patches are being written, so the menus are made anew when they open.
    func menuNeedsUpdate(_ menu: NSMenu) {
        if menu === patches.menu { fillPatches() } else { fillSounds() }
    }

    func fillMenus() {
        fillPatches()
        fillSounds()
    }

    func fillPatches() {
        let menu = patches.menu!
        menu.removeAllItems()
        var groups: [String: [String]] = [:]
        for module in foundPatches() { groups[group(of: module), default: []].append(module) }
        let order = ["", "triptych", "studies", "demo", "cookbook"]
        let names = order.filter { groups[$0] != nil } + groups.keys.filter { !order.contains($0) }.sorted()
        for name in names {
            if !name.isEmpty { menu.addItem(.sectionHeader(title: words(name))) }
            for module in groups[name]! { add(self.name(of: module), module, #selector(choosePatch), to: menu) }
        }
        if !groups.values.joined().contains(patch) { add(name(of: patch), patch, #selector(choosePatch), to: menu) }
        menu.addItem(.separator())
        add("Open Patch File…", nil, #selector(openPatch), to: menu)
        select(patch, in: patches)
    }

    func fillSounds() {
        let menu = sounds.menu!
        menu.removeAllItems()
        add("The Patch’s Own Sound", "patch", #selector(chooseSound), to: menu)
        add("Test Groove", "test:groove", #selector(chooseSound), to: menu)
        add("Silence", "test:silence", #selector(chooseSound), to: menu)
        if sound.hasPrefix("/") {
            add(URL(fileURLWithPath: sound).lastPathComponent, sound, #selector(chooseSound), to: menu)
        }
        menu.addItem(.separator())
        add("Choose Track…", nil, #selector(openTrack), to: menu)
        select(sound, in: sounds)
    }

    func add(_ title: String, _ value: String?, _ action: Selector, to menu: NSMenu) {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: "")
        item.target = self
        item.representedObject = value
        menu.addItem(item)
    }

    func select(_ value: String, in button: NSPopUpButton) {
        button.select(button.menu!.items.first { $0.representedObject as? String == value })
    }

    func foundPatches() -> [String] {
        let folder = project.appendingPathComponent("projects")
        guard let files = FileManager.default.enumerator(atPath: folder.path) else { return [] }
        return files.compactMap { $0 as? String }.filter { file in
            guard file.hasSuffix(".py"), !file.contains("sketchbook/"), !file.contains(" ") else { return false }
            let text = try? String(contentsOf: folder.appendingPathComponent(file), encoding: .utf8)
            return text?.contains("\ndef oblique_patch(") ?? false
        }
        .map { "projects." + $0.dropLast(3).replacingOccurrences(of: "/", with: ".") }
        .sorted()
    }

    /// `projects.studies.shore` is Shore in Studies, and `projects.umbra.patch` is Umbra.
    func parts(of module: String) -> [String] {
        var parts = module.split(separator: ".").map(String.init)
        if parts.first == "projects" { parts.removeFirst() }
        if parts.count > 1, parts.last == "patch" { parts.removeLast() }
        return parts
    }

    func group(of module: String) -> String { parts(of: module).count > 1 ? parts(of: module)[0] : "" }

    func name(of patch: String) -> String {
        if patch.hasPrefix("/") { return URL(fileURLWithPath: patch).lastPathComponent }
        let last = parts(of: patch).last ?? patch
        return words(last.hasPrefix("demo_") ? String(last.dropFirst(5)) : last)
    }

    func words(_ name: String) -> String { name.replacingOccurrences(of: "_", with: " ").capitalized }

    @objc func choosePatch(_ item: NSMenuItem) {
        patch = item.representedObject as! String
        play()
    }

    @objc func chooseSound(_ item: NSMenuItem) {
        sound = item.representedObject as! String
        play()
    }

    @objc func openPatch() {
        choose([UTType(filenameExtension: "py")!], from: project.appendingPathComponent("projects")) {
            self.patch = $0
        }
    }

    @objc func openTrack() {
        choose(["wav", "flac", "aiff", "aif", "ogg"].compactMap { UTType(filenameExtension: $0) }, from: nil) {
            self.sound = $0
        }
    }

    func choose(_ types: [UTType], from folder: URL?, then keep: @escaping (String) -> Void) {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = types
        panel.directoryURL = folder
        panel.beginSheetModal(for: window) { answer in
            if answer == .OK, let url = panel.url {
                keep(url.path)
                self.play()
            }
            self.fillMenus()
        }
        fillMenus()  // the button shows "Choose…" otherwise
    }

    func updateToolbar() {
        playButton.title = playNext || (show.map { !$0.stopping } ?? false) ? "Stop" : "Play"
        for control in [playButton, patches, sounds] { control.isEnabled = !updating }
        select(patch, in: patches)
        select(sound, in: sounds)
    }

    // MARK: Window

    lazy var page: WKWebView = {
        let settings = WKWebViewConfiguration()
        settings.websiteDataStore = .nonPersistent()
        settings.preferences.isElementFullscreenEnabled = true
        let page = WKWebView(frame: .zero, configuration: settings)
        page.navigationDelegate = self
        page.underPageBackgroundColor = background
        return page
    }()

    lazy var status = StatusView(
        background: background, target: self, play: #selector(play), logs: #selector(showLogs))

    lazy var window: Window = {
        let window = Window(
            contentRect: NSRect(x: 0, y: 0, width: 1320, height: 860),
            styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "Oblique"
        window.backgroundColor = background
        window.appearance = NSAppearance(named: .darkAqua)
        window.minSize = NSSize(width: 820, height: 500)
        window.tabbingMode = .disallowed
        window.collectionBehavior.insert(.fullScreenPrimary)
        window.isReleasedWhenClosed = false
        let toolbar = NSToolbar(identifier: "Oblique")
        toolbar.delegate = self
        toolbar.displayMode = .iconOnly
        window.toolbar = toolbar
        window.toolbarStyle = .unified
        for view in [page, status] as [NSView] {
            view.frame = window.contentView!.bounds
            view.autoresizingMask = [.width, .height]
            window.contentView!.addSubview(view)
        }
        window.center()
        window.setFrameAutosaveName("Oblique")
        return window
    }()

    static let controls = ["patch", "sound", "play"].map { NSToolbarItem.Identifier($0) }
    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { Self.controls }
    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { Self.controls }

    func toolbar(
        _ toolbar: NSToolbar, itemForItemIdentifier identifier: NSToolbarItem.Identifier,
        willBeInsertedIntoToolbar flag: Bool
    ) -> NSToolbarItem? {
        let item = NSToolbarItem(itemIdentifier: identifier)
        item.view = [patches, sounds, playButton][Self.controls.firstIndex(of: identifier)!]
        item.label = identifier.rawValue.capitalized
        return item
    }

    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        guard let show, show.opened, !show.stopping else { return }
        status.isHidden = true
        window.makeFirstResponder(page)
    }

    func webView(
        _ view: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error
    ) {
        if (error as? URLError)?.code == .cancelled || show?.stopping != false { return }
        fail("The light path did not open.", error.localizedDescription)
    }

    func webViewWebContentProcessDidTerminate(_ view: WKWebView) {
        if show?.stopping == false { view.reload() }
    }

    @objc func showLogs() { NSWorkspace.shared.open(logs) }

    /// `kill -USR1 <pid>` saves a picture of the page, for checking what it shows.
    lazy var pictureSignal: DispatchSourceSignal = {
        signal(SIGUSR1, SIG_IGN)
        let source = DispatchSource.makeSignalSource(signal: SIGUSR1, queue: .main)
        source.setEventHandler {
            let view = self.window.contentView!
            let save = { (image: NSBitmapImageRep?) in
                let file = self.logs.appendingPathComponent("window.png")
                try? image?.representation(using: .png, properties: [:])?.write(to: file)
            }
            if self.status.isHidden {
                self.page.takeSnapshot(with: nil) { image, _ in
                    save(image?.tiffRepresentation.flatMap { NSBitmapImageRep(data: $0) })
                }
            } else if let image = view.bitmapImageRepForCachingDisplay(in: view.bounds) {
                view.cacheDisplay(in: view.bounds, to: image)
                save(image)
            }
        }
        return source
    }()
}

let delegate = App()
let app = NSApplication.shared
app.setActivationPolicy(.regular)
app.delegate = delegate

func addMenu(_ title: String, _ items: [NSMenuItem]) {
    let menu = NSMenu(title: title)
    menu.items = items
    let holder = NSMenuItem()
    holder.submenu = menu
    app.mainMenu!.addItem(holder)
}

func item(
    _ title: String, _ action: Selector, _ key: String = "", _ flags: NSEvent.ModifierFlags = .command,
    target: AnyObject? = nil
) -> NSMenuItem {
    let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
    item.keyEquivalentModifierMask = flags
    item.target = target
    return item
}

app.mainMenu = NSMenu()
addMenu("Oblique", [
    item("About Oblique", #selector(NSApplication.orderFrontStandardAboutPanel(_:))),
    .separator(),
    item("Update Oblique", #selector(App.update), target: delegate),
    item("Show Logs", #selector(App.showLogs), target: delegate),
    .separator(),
    item("Hide Oblique", #selector(NSApplication.hide(_:)), "h"),
    item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]),
    .separator(),
    item("Quit Oblique", #selector(NSApplication.terminate(_:)), "q"),
])
addMenu("File", [
    item("Open Patch File…", #selector(App.openPatch), "o", target: delegate),
    item("Choose Track…", #selector(App.openTrack), "o", [.command, .shift], target: delegate),
    .separator(),
    item("Close", #selector(NSWindow.performClose(_:)), "w"),
])
addMenu("Edit", [
    item("Copy", #selector(NSText.copy(_:)), "c"),
    item("Select All", #selector(NSText.selectAll(_:)), "a"),
])
addMenu("Show", [
    item("Play or Stop", #selector(App.playOrStop), ".", target: delegate),
    item("Start Again", #selector(App.play), "r", target: delegate),
])
addMenu("Window", [
    item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"),
    item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control]),
])
app.run()
