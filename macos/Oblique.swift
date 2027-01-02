import AppKit
import MetalKit
import UniformTypeIdentifiers
import WebKit

/// The page handles its own keys, so an unhandled one should not beep.
final class Window: NSWindow {
    override func noResponder(for selector: Selector) {
        if selector != #selector(keyDown(with:)) { super.noResponder(for: selector) }
    }
}

/// The app icon across the whole window: a slanted line, and light that falls away from it as points.
/// `icon/oblique-icon.frag` draws the same, standing still. A point is one pixel of the screen.
final class FadingView: MTKView, MTKViewDelegate {
    private static let shader = """
        #include <metal_stdlib>
        using namespace metal;
        struct Look { float2 size; float pixel; float time; float4 light; float4 ground; };

        vertex float4 corner(uint i [[vertex_id]]) { return float4(i == 1 ? 3 : -1, i == 2 ? 3 : -1, 0, 1); }

        // Between 0 and 1, and always the same for a point, which so goes out once and for all on its way.
        float hash(int2 p, uint layer) {
            uint h = uint(p.x) * 0x9e3779b1u ^ uint(p.y) * 0x85ebca77u ^ layer * 0xc2b2ae3du;
            h = (h ^ h >> 15) * 0x2c1b3c6du;
            h = (h ^ h >> 12) * 0x297a2d39u;
            return float((h ^ h >> 15) >> 8) / 16777216.0;
        }

        fragment float4 fading(float4 at [[position]], constant Look &look [[buffer(0)]]) {
            const float slope = 58 * M_PI_F / 180;
            const float2 along = float2(cos(slope), -sin(slope)), away = float2(sin(slope), cos(slope));
            float2 p = at.xy - look.size * float2(0.6, 0.5);
            float far = dot(p, away), unit = look.size.y * 0.62, aside = dot(p, along) / unit;
            float line = saturate(0.5 * look.pixel + 0.5 - abs(far));
            float on = 0;
            if (far > 0) {
                float light = 0.5 * exp(-far / unit * 4.6 - aside * aside * 0.35);
                // Three sheets of points, each with a third of the light. They fall at speeds of their own.
                for (uint layer = 0; layer < 3; layer++) {
                    float2 fallen = away * look.time * look.pixel * (10 + 8 * float(layer));
                    int2 cell = int2(at.xy - floor(fallen));
                    on = max(on, step(hash(cell, layer), 1 - pow(1 - light, 1.0 / 3)));
                }
            }
            return mix(look.ground, look.light, max(on, line));
        }
        """
    private struct Look {
        var size = SIMD2<Float>()
        var pixel: Float = 1
        var time: Float = 0
        var light = SIMD4<Float>()
        var ground = SIMD4<Float>()
    }

    private var commands: MTLCommandQueue?
    private var pipeline: MTLRenderPipelineState?
    private var began = CACurrentMediaTime()
    private let ground: NSColor
    /// The light falls while true. Otherwise it stands still and grey.
    var working = false {
        didSet {
            let moves = working && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
            enableSetNeedsDisplay = !moves
            isPaused = !moves
            needsDisplay = true
        }
    }

    init(ground: NSColor) {
        self.ground = ground
        super.init(frame: .zero, device: MTLCreateSystemDefaultDevice())
        delegate = self
        working = false
        colorspace = CGColorSpace(name: CGColorSpace.sRGB)
        guard let device, let library = try? device.makeLibrary(source: Self.shader, options: nil) else { return }
        let look = MTLRenderPipelineDescriptor()
        look.vertexFunction = library.makeFunction(name: "corner")
        look.fragmentFunction = library.makeFunction(name: "fading")
        look.colorAttachments[0].pixelFormat = colorPixelFormat
        pipeline = try? device.makeRenderPipelineState(descriptor: look)
        commands = device.makeCommandQueue()
    }

    required init(coder: NSCoder) { fatalError() }

    func mtkView(_ view: MTKView, drawableSizeWillChange size: CGSize) { needsDisplay = true }

    func draw(in view: MTKView) {
        guard let pipeline, let pass = currentRenderPassDescriptor, let drawable = currentDrawable,
            let buffer = commands?.makeCommandBuffer(), let encoder = buffer.makeRenderCommandEncoder(descriptor: pass)
        else { return }
        var look = Look()
        look.size = SIMD2(Float(drawableSize.width), Float(drawableSize.height))
        look.pixel = Float(window?.backingScaleFactor ?? 2)
        look.time = isPaused ? 0 : Float(CACurrentMediaTime() - began)
        look.light = Self.parts(working ? Self.light : Self.still)
        look.ground = Self.parts(ground)
        encoder.setRenderPipelineState(pipeline)
        encoder.setFragmentBytes(&look, length: MemoryLayout<Look>.stride, index: 0)
        encoder.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
        encoder.endEncoding()
        buffer.present(drawable)
        buffer.commit()
    }

    private static func parts(_ color: NSColor) -> SIMD4<Float> {
        SIMD4(Float(color.redComponent), Float(color.greenComponent), Float(color.blueComponent), 1)
    }

    // --text and --side in page.css
    static let light = NSColor(srgbRed: 0xef / 255, green: 0xe6 / 255, blue: 0xd8 / 255, alpha: 1)
    static let still = NSColor(srgbRed: 0x6d / 255, green: 0x64 / 255, blue: 0x56 / 255, alpha: 1)
}

/// Covers the page whenever there is no show to see, so the window is never blank.
final class StatusView: NSView {
    let fading: FadingView
    let title = NSTextField(wrappingLabelWithString: "")
    let detail = NSTextField(wrappingLabelWithString: "")
    let buttons = NSStackView()

    init(background: NSColor, target: AnyObject, play: Selector, logs: Selector) {
        fading = FadingView(ground: background)
        super.init(frame: .zero)
        fading.autoresizingMask = [.width, .height]
        addSubview(fading)
        let name = NSTextField(labelWithString: "")
        name.attributedStringValue = NSAttributedString(
            string: "OBLIQUE",
            attributes: [
                .font: NSFont.monospacedSystemFont(ofSize: 22, weight: .semibold), .foregroundColor: FadingView.light,
                .kern: 4.4,
            ])
        title.font = .systemFont(ofSize: 14)
        detail.font = .systemFont(ofSize: 13)
        detail.textColor = .secondaryLabelColor
        detail.isSelectable = true
        let again = NSButton(title: "Try Again", target: target, action: play)
        again.keyEquivalent = "\r"
        buttons.setViews([NSButton(title: "Show Logs", target: target, action: logs), again], in: .leading)
        let stack = NSStackView(views: [name, title, detail, buttons])
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 12
        stack.translatesAutoresizingMaskIntoConstraints = false
        addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 48),
            stack.topAnchor.constraint(equalTo: topAnchor, constant: 48),
            stack.widthAnchor.constraint(lessThanOrEqualTo: widthAnchor, multiplier: 0.55, constant: -48),
            stack.widthAnchor.constraint(lessThanOrEqualToConstant: 560),
        ])
    }

    required init?(coder: NSCoder) { fatalError() }

    override var isHidden: Bool {
        didSet { if isHidden { fading.working = false } }
    }

    func show(_ title: String, _ detail: String = "", working: Bool = false, failed: Bool = false) {
        self.title.stringValue = title
        self.title.textColor = working ? .secondaryLabelColor : FadingView.light
        self.detail.stringValue = detail
        self.detail.isHidden = detail.isEmpty
        if fading.working != working { fading.working = working }
        buttons.isHidden = !failed
        isHidden = false
        fading.needsDisplay = true  // what it drew before it was hidden is out of date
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

/// What Back returns to: a patch, and the module or input that was chosen in it, as the page's address has it.
struct Place: Equatable {
    var patch: String
    var choice = ""
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuDelegate, NSToolbarDelegate,
    WKNavigationDelegate, WKScriptMessageHandler
{
    let home = FileManager.default.homeDirectoryForCurrentUser
    let project = URL(fileURLWithPath: Bundle.main.object(forInfoDictionaryKey: "ObliqueProject") as! String)
    lazy var support = home.appendingPathComponent("Library/Application Support/Oblique App")
    lazy var logs = home.appendingPathComponent("Library/Logs/Oblique")
    lazy var showLog = logs.appendingPathComponent("show.log")
    let background = NSColor(srgbRed: 0x0d / 255, green: 0x0c / 255, blue: 0x0a / 255, alpha: 1)

    var show: Show?
    var playNext = false  // once the show before has ended
    var afterStop: (() -> Void)?
    var updating = false
    var activity: NSObjectProtocol?

    /// Its patch is a module path below the project, or the path of a file.
    lazy var place = Place(patch: UserDefaults.standard.string(forKey: "patch") ?? "projects.studies.shore")
    var past: [Place] = []
    var walking = false  // through the patches with the keys, which is one step for Back
    var patch: String { place.patch }

    // What stays the same from patch to patch, and until the next time.
    /// The factor on the full width and height that is drawn: 2 is 4K. 0 leaves it to `oblique path`.
    var scale: Double {
        get { UserDefaults.standard.double(forKey: "scale") }
        set { UserDefaults.standard.set(newValue, forKey: "scale") }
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
        if scale > 0 { process.arguments! += ["--render-scale", String(max(0.25, min(2, scale)))] }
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
            let url = URL(string: word + place.choice)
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

    // MARK: Going places

    /// Plays another patch, which Back returns from.
    func go(to patch: String, walking: Bool = false) {
        if updating { return }
        if patch != self.patch { move(to: Place(patch: patch), replacing: walking && self.walking) }
        self.walking = walking
        play()
    }

    func move(to next: Place, replacing: Bool) {
        if !replacing { past = (past + [place]).suffix(100) }
        if past.last == next { past.removeLast() }  // already there again
        place = next
        UserDefaults.standard.set(patch, forKey: "patch")
        updateToolbar()
    }

    @objc func back() {
        guard !updating, let last = past.popLast() else { return NSSound.beep() }
        let samePatch = last.patch == patch
        place = last
        walking = false
        UserDefaults.standard.set(patch, forKey: "patch")
        updateToolbar()
        guard samePatch, show?.opened == true, show?.stopping == false else { return play() }
        page.callAsyncJavaScript(
            "location.replace(place || '#')", arguments: ["place": last.choice], in: nil, in: .page)
    }

    /// The page says where it is, which size was chosen, and when Space was pressed.
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, show?.stopping == false, let said = message.body as? [String: Any]
        else { return }
        if let choice = said["place"] as? String {
            move(to: Place(patch: patch, choice: choice), replacing: said["walking"] as? Bool ?? false)
            walking = false
        }
        if let scale = said["scale"] as? Double { self.scale = scale }
        if said["toggle"] != nil { playOrStop() }
    }

    @objc func patchAbove() { walk(-1) }
    @objc func patchBelow() { walk(1) }

    func walk(_ step: Int) {
        let all = foundPatches().flatMap(\.modules)
        guard !all.isEmpty else { return NSSound.beep() }
        let next = all.firstIndex(of: patch).map { $0 + step } ?? 0
        all.indices.contains(next) ? go(to: all[next], walking: true) : NSSound.beep()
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
    lazy var backButton: NSButton = {
        let image = NSImage(systemSymbolName: "chevron.left", accessibilityDescription: "Back")!
        let button = NSButton(image: image, target: self, action: #selector(back))
        button.bezelStyle = .toolbar
        button.toolTip = "Back (⌘[)"
        return button
    }()
    lazy var playButton: NSButton = {
        let button = NSButton(title: "Stop", target: self, action: #selector(playOrStop))
        button.bezelStyle = .toolbar
        button.toolTip = "Stop or play (Space)"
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
        let groups = foundPatches()
        for (group, modules) in groups {
            if !group.isEmpty { menu.addItem(.sectionHeader(title: words(group))) }
            for module in modules { add(name(of: module), module, #selector(choosePatch), to: menu) }
        }
        if !groups.contains(where: { $0.modules.contains(patch) }) {
            add(name(of: patch), patch, #selector(choosePatch), to: menu)
        }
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

    /// In the order of the menu.
    func foundPatches() -> [(group: String, modules: [String])] {
        let folder = project.appendingPathComponent("projects")
        guard let files = FileManager.default.enumerator(atPath: folder.path) else { return [] }
        let modules = files.compactMap { $0 as? String }.filter { file in
            guard file.hasSuffix(".py"), !file.contains("sketchbook/"), !file.contains(" ") else { return false }
            let text = try? String(contentsOf: folder.appendingPathComponent(file), encoding: .utf8)
            return text?.contains("\ndef oblique_patch(") ?? false
        }
        .map { "projects." + $0.dropLast(3).replacingOccurrences(of: "/", with: ".") }
        .sorted()
        let groups = Dictionary(grouping: modules, by: group(of:))
        let order = ["", "triptych", "studies", "demo", "cookbook"]
        let names = order.filter { groups[$0] != nil } + groups.keys.filter { !order.contains($0) }.sorted()
        return names.map { ($0, groups[$0]!) }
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
        go(to: item.representedObject as! String)
    }

    @objc func chooseSound(_ item: NSMenuItem) {
        sound = item.representedObject as! String
        play()
    }

    @objc func openPatch() {
        choose([UTType(filenameExtension: "py")!], from: project.appendingPathComponent("projects")) {
            self.go(to: $0)
        }
    }

    @objc func openTrack() {
        choose(["wav", "flac", "aiff", "aif", "ogg"].compactMap { UTType(filenameExtension: $0) }, from: nil) {
            self.sound = $0
            self.play()
        }
    }

    func choose(_ types: [UTType], from folder: URL?, then keep: @escaping (String) -> Void) {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = types
        panel.directoryURL = folder
        panel.beginSheetModal(for: window) { answer in
            if answer == .OK, let url = panel.url {
                keep(url.path)
            }
            self.fillMenus()
        }
        fillMenus()  // the button shows "Choose…" otherwise
    }

    func updateToolbar() {
        let playing = playNext || (show.map { !$0.stopping } ?? false)
        playButton.title = playing ? "Stop" : "Play"
        playButton.keyEquivalent = playing ? "" : " "  // while it plays, the page has the keys
        backButton.isEnabled = !updating && !past.isEmpty
        if let menu = patches.menu, !menu.items.contains(where: { $0.representedObject as? String == patch }) {
            fillPatches()
        }
        for control in [playButton, patches, sounds] { control.isEnabled = !updating }
        select(patch, in: patches)
        select(sound, in: sounds)
    }

    // MARK: Window

    lazy var page: WKWebView = {
        let settings = WKWebViewConfiguration()
        settings.websiteDataStore = .nonPersistent()
        settings.preferences.isElementFullscreenEnabled = true
        settings.userContentController.add(self, name: "oblique")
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

    static let controls = ["back", "patch", "sound", "play"].map { NSToolbarItem.Identifier($0) }
    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { Self.controls }
    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { Self.controls }

    func toolbar(
        _ toolbar: NSToolbar, itemForItemIdentifier identifier: NSToolbarItem.Identifier,
        willBeInsertedIntoToolbar flag: Bool
    ) -> NSToolbarItem? {
        let item = NSToolbarItem(itemIdentifier: identifier)
        item.view = [backButton, patches, sounds, playButton][Self.controls.firstIndex(of: identifier)!]
        item.label = identifier.rawValue.capitalized
        item.isNavigational = identifier == Self.controls[0]  // before the title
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
addMenu("Go", [
    item("Back", #selector(App.back), "[", target: delegate),
    .separator(),
    item("Patch Above", #selector(App.patchAbove), "\u{F700}", target: delegate),
    item("Patch Below", #selector(App.patchBelow), "\u{F701}", target: delegate),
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
