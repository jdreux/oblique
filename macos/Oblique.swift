import AppKit
import CoreMIDI
import MetalKit
import UniformTypeIdentifiers
import WebKit

/// The page handles its own keys, so an unhandled one should not beep.
final class Window: NSWindow {
    override func noResponder(for selector: Selector) {
        if selector != #selector(keyDown(with:)) { super.noResponder(for: selector) }
    }

    private static let bar: CGFloat = 50  // the height of the header in page.css, which is the title bar too
    private var pressed: NSEvent?

    override func sendEvent(_ event: NSEvent) {
        if event.type == .leftMouseDown { pressed = event }
        if event.type == .leftMouseUp { pressed = nil }
        super.sendEvent(event)
    }

    /// Moves with the mouse, which the page says was pressed on an empty place of its bar.
    func drag() {
        if let pressed { performDrag(with: pressed) }
    }

    /// Puts the three window buttons in the middle of the bar. macOS puts them back at times.
    func placeButtons() {
        let buttons = [.closeButton, .miniaturizeButton, .zoomButton].compactMap { standardWindowButton($0) }
        guard !styleMask.contains(.fullScreen), let strip = buttons.first?.superview?.superview else { return }
        strip.frame = NSRect(x: 0, y: frame.height - Self.bar, width: frame.width, height: Self.bar)
        for (index, button) in buttons.enumerated() {
            button.setFrameOrigin(NSPoint(x: 16 + CGFloat(index) * 20, y: (Self.bar - button.frame.height) / 2))
        }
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

    override func mouseDown(with event: NSEvent) { window?.performDrag(with: event) }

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

/// Covers the page whenever there is no show to see, so the window is never blank. Its light falls behind the home screen.
final class StatusView: NSView {
    let fading: FadingView
    let title = NSTextField(wrappingLabelWithString: "")
    let detail = NSTextField(wrappingLabelWithString: "")
    let buttons = NSStackView()

    let again: NSButton
    private let showLogs: NSButton
    private let stack = NSStackView()

    init(background: NSColor, target: AnyObject, play: Selector, logs: Selector, patches: Selector) {
        again = NSButton(title: "Try Again", target: target, action: play)
        showLogs = NSButton(title: "Show Logs", target: target, action: logs)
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
        let choose = NSButton(title: "Choose Patch", target: target, action: patches)
        buttons.setViews([again, choose, showLogs], in: .leading)
        stack.setViews([name, title, detail, buttons], in: .top)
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

    func show(
        _ title: String, _ detail: String = "", working: Bool = false, failed: Bool = false
    ) {
        self.title.stringValue = title
        self.title.textColor = working ? .secondaryLabelColor : FadingView.light
        self.detail.stringValue = detail
        self.detail.isHidden = detail.isEmpty
        if fading.working != working { fading.working = working }
        buttons.isHidden = !failed
        again.keyEquivalent = failed ? "\r" : ""  // while a patch plays, the page has the keys
        stack.isHidden = false
        isHidden = false
        fading.needsDisplay = true  // what it drew before it was hidden is out of date
    }

    /// Only the light, for the home screen.
    func showLight() {
        stack.isHidden = true
        again.keyEquivalent = ""
        isHidden = false
        fading.working = true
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

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuDelegate, NSMenuItemValidation,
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

    // What stays the same from patch to patch, and until the next time. The page keeps its own settings.
    /// What `oblique path --audio` takes.
    var sound: String {
        get { UserDefaults.standard.string(forKey: "sound") ?? "patch" }
        set { UserDefaults.standard.set(newValue, forKey: "sound") }
    }
    /// The patches that were played, the last one first.
    var recent: [String] {
        get { UserDefaults.standard.stringArray(forKey: "recent") ?? [] }
        set { UserDefaults.standard.set(newValue, forKey: "recent") }
    }
    /// Folders of patches outside the project.
    var folders: [String] {
        get { UserDefaults.standard.stringArray(forKey: "folders") ?? [] }
        set { UserDefaults.standard.set(newValue, forKey: "folders") }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)
        pictureSignal.resume()
        window.makeKeyAndOrderFront(nil)
        window.placeButtons()
        NSApp.activate(ignoringOtherApps: true)
        hasPatch ? play() : goHome()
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
        homeScreen.isHidden = true
        status.show("Starting \(name(of: patch))…", working: true)
        playNext = true
        if let show { show.stop() } else { start() }
        tellPage()
    }

    /// Whether the page of a show is there to see, or covered by the home screen only.
    var onPage: Bool { show?.opened == true && show?.stopping == false && (atHome || status.isHidden) }

    /// A patch stops where it is and goes on from there. One that is still starting is given up.
    @objc func playOrStop() {
        if updating { return }
        if atHome { return hasPatch ? leaveHome() : showOpener() }
        if onPage { return page.evaluateJavaScript("window.oblique?.toggle(); null") }
        playNext || show?.stopping == false ? goHome() : play()
    }

    /// The display stays on while a patch plays.
    func stayAwake(_ on: Bool) {
        if on == (activity != nil) { return }
        activity.map(ProcessInfo.processInfo.endActivity)
        activity =
            on
            ? ProcessInfo.processInfo.beginActivity(
                options: [.userInitiated, .idleDisplaySleepDisabled, .latencyCritical], reason: "A patch is playing")
            : nil
    }

    // MARK: Home

    /// What `home.html` shows over the falling light: the way to a patch and to the settings. A fresh install starts there.
    lazy var homeScreen: WKWebView = layer("home")
    var atHome: Bool { !homeScreen.isHidden }

    /// Whether there is a patch to go on with.
    var hasPatch: Bool {
        UserDefaults.standard.string(forKey: "patch") != nil
            && FileManager.default.fileExists(atPath: file(of: patch))
    }

    /// The patch stands still meanwhile, with everything that was changed, and goes on when the person comes back.
    @objc func goHome() {
        if updating { return }
        if atHome { return hasPatch ? leaveHome() : NSSound.beep() }
        if onPage {
            page.evaluateJavaScript("window.oblique?.away(); null")
        } else {
            playNext = false
            show?.stop()
        }
        if !opener.isHidden { hideOpener() }
        homeScreen.isHidden = false
        status.showLight()
        window.makeFirstResponder(homeScreen)
        fillHome()
    }

    func leaveHome() {
        guard onPage else { return play() }
        homeScreen.isHidden = true
        status.isHidden = true
        window.makeFirstResponder(page)
        page.evaluateJavaScript("window.oblique?.returned(); null")
    }

    func fillHome() {
        let missing = UserDefaults.standard.string(forKey: "patch") != nil && !hasPatch
        let others = recent.filter { $0 != patch && FileManager.default.fileExists(atPath: file(of: $0)) }
        let about: [String: Any] = [
            "patch": hasPatch ? name(of: patch) : "",
            "open": onPage, "notice": missing ? "\(name(of: patch)) is no longer there." : "",
            "recent": others.prefix(5).map { ["patch": $0, "name": name(of: $0)] },
            "sound": soundName(sound), "kept": kept(), "inputs": midiInputs(),
        ]
        homeScreen.callAsyncJavaScript("window.home?.(about)", arguments: ["about": about], in: nil, in: .page)
    }

    func hearHome(_ message: WKScriptMessage) {
        guard atHome, let said = message.body as? [String: Any] else { return }
        if said["ready"] != nil { fillHome() }
        if said["return"] != nil { back() }
        if said["open"] != nil { showOpener() }
        if said["logs"] != nil { showLogs() }
        if said["update"] != nil { update() }
        if let chosen = said["play"] as? String { open(chosen) }
        if let name = said["keep"] as? String, let value = said["value"] { keep(name, value) }
        hearMouse(said, in: homeScreen)
    }

    /// The names of the MIDI inputs that are connected, as the settings of a show have them.
    func midiInputs() -> [String] {
        (0..<MIDIGetNumberOfSources()).compactMap { index in
            var name: Unmanaged<CFString>?
            MIDIObjectGetStringProperty(MIDIGetSource(index), kMIDIPropertyDisplayName, &name)
            return name?.takeRetainedValue() as String?
        }
    }

    // What the page keeps for the next patch, in the file of `remembered.py`, which checks it.
    lazy var keptFile: URL = {
        let folder = ProcessInfo.processInfo.environment["XDG_CONFIG_HOME"].map { URL(fileURLWithPath: $0) }
        return (folder ?? home.appendingPathComponent(".config")).appendingPathComponent("oblique/page.json")
    }()

    func kept() -> [String: Any] {
        let data = (try? Data(contentsOf: keptFile)) ?? Data()
        return (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
    }

    /// A show that stands still behind the home screen takes the setting too, and keeps it.
    func keep(_ name: String, _ value: Any) {
        if onPage {
            page.callAsyncJavaScript(
                "window.oblique?.keep(name, value)", arguments: ["name": name, "value": value], in: nil, in: .page)
            return
        }
        let all = kept().merging([name: value]) { $1 }
        try? FileManager.default.createDirectory(
            at: keptFile.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? JSONSerialization.data(withJSONObject: all).write(to: keptFile, options: .atomic)
    }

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
            "OBLIQUE_STILLS": project.appendingPathComponent(".oblique/stills").path,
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
        recent = Array(([patch] + recent.filter { $0 != patch }).prefix(12))
        UserDefaults.standard.set(patch, forKey: "patch")
        stayAwake(true)
        tellPage()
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
        stayAwake(false)
        tellPage()
        if let afterStop {
            self.afterStop = nil
            return afterStop()
        }
        if playNext { return start() }
        if atHome { return }  // it is started again from there
        if !show.stopping {
            fail(show.opened ? "The show stopped by itself." : "\(name(of: patch)) could not start.", lastWords())
        }
    }

    func fail(_ title: String, _ detail: String) {
        status.show(title, detail, failed: true)
        tellPage()
    }

    func lastWords() -> String {
        let text = (try? String(contentsOf: showLog, encoding: .utf8)) ?? ""
        let lines = text.split(separator: "\n").suffix(4).joined(separator: "\n")
        return lines.isEmpty ? "The log does not say why." : String(lines.suffix(600))
    }

    // MARK: Going places

    /// Plays a patch that was chosen, or goes on with it if it is there already.
    func open(_ chosen: String) {
        if chosen != patch || show?.stopping != false { return go(to: chosen) }
        if atHome { leaveHome() }
    }

    /// Plays another patch, which Back returns from.
    func go(to patch: String, walking: Bool = false) {
        if updating { return }
        if patch != self.patch { move(to: Place(patch: patch), replacing: walking && self.walking) }
        self.walking = walking
        play()
    }

    func move(to next: Place, replacing: Bool) {
        if !replacing, UserDefaults.standard.string(forKey: "patch") != nil { past = (past + [place]).suffix(100) }
        if past.last == next { past.removeLast() }  // already there again
        place = next
        UserDefaults.standard.set(patch, forKey: "patch")
        tellPage()
    }

    @objc func back() {
        if atHome { return hasPatch ? leaveHome() : NSSound.beep() }
        guard !updating, let last = past.popLast() else { return NSSound.beep() }
        let samePatch = last.patch == patch
        place = last
        walking = false
        UserDefaults.standard.set(patch, forKey: "patch")
        tellPage()
        guard samePatch, show?.opened == true, show?.stopping == false else { return play() }
        page.callAsyncJavaScript(
            "location.replace(place || '#')", arguments: ["place": last.choice], in: nil, in: .page)
    }

    /// The page says where it is, and which of its buttons for the app was pressed.
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        if message.name == "open" { return hearOpener(message) }
        if message.name == "home" { return hearHome(message) }
        guard message.frameInfo.isMainFrame, show?.stopping == false, let said = message.body as? [String: Any]
        else { return }
        if let choice = said["place"] as? String {
            move(to: Place(patch: patch, choice: choice), replacing: said["walking"] as? Bool ?? false)
            walking = false
        }
        if said["ready"] != nil { tellPage() }
        if let paused = said["paused"] as? Bool { stayAwake(!paused) }
        if said["home"] != nil { goHome() }
        if said["back"] != nil { back() }
        if said["update"] != nil { update() }
        if said["logs"] != nil { showLogs() }
        if said["open"] != nil { showOpener() }
        hearMouse(said, in: page)
    }

    /// The mouse was pressed on an empty place, which moves the window, or on the button of the sounds.
    func hearMouse(_ said: [String: Any], in view: WKWebView) {
        if let clicks = said["drag"] as? Int { clicks == 2 ? window.performZoom(nil) : window.drag() }
        if said["menu"] != nil, let x = said["x"] as? Double, let y = said["y"] as? Double {
            let place = NSPoint(x: x, y: view.isFlipped ? y : view.bounds.height - y)
            DispatchQueue.main.async {  // after this message, as it waits until something is chosen
                self.soundMenu.popUp(positioning: nil, at: place, in: view)
            }
        }
    }

    @objc func patchAbove() { walk(-1) }
    @objc func patchBelow() { walk(1) }

    func walk(_ step: Int) {
        let all = foundPatches().flatMap(\.patches)
        guard !all.isEmpty else { return NSSound.beep() }
        let next = all.firstIndex(of: patch).map { $0 + step } ?? 0
        all.indices.contains(next) ? go(to: all[next], walking: true) : NSSound.beep()
    }

    // MARK: Update

    @objc func update() {
        if updating { return }
        playNext = false
        homeScreen.isHidden = true
        status.show("Updating Oblique…", "It opens again when it is done.", working: true)
        updating = true
        tellPage()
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
                self.tellPage()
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

    // MARK: Opening a patch

    /// The list that `open.html` shows over the window: a few letters find a patch. It is there without a show too.
    lazy var opener: WKWebView = layer("open")

    /// A page of the app's own over the window, hidden at first. It answers by the handler of its name.
    func layer(_ name: String) -> WKWebView {
        let settings = WKWebViewConfiguration()
        settings.websiteDataStore = .nonPersistent()
        settings.userContentController.add(self, name: name)
        let view = WKWebView(frame: .zero, configuration: settings)
        view.setValue(false, forKey: "drawsBackground")  // what is below shows through
        view.isHidden = true
        view.loadFileURL(
            project.appendingPathComponent("oblique/path_ui/static/\(name).html"), allowingReadAccessTo: project)
        return view
    }

    @objc func showOpener() {
        if updating { return }
        if !opener.isHidden { return hideOpener() }
        opener.isHidden = false
        status.again.isEnabled = false  // Space and Return are for the list
        window.makeFirstResponder(opener)
        fillOpener()
    }

    func hideOpener() {
        opener.isHidden = true
        status.again.isEnabled = true
        window.makeFirstResponder(atHome ? homeScreen : status.isHidden ? page : nil)
    }

    func fillOpener(again: Bool = false) {
        var groups: [String: String] = [:]
        let found = foundPatches()
        for (title, folder, _) in found where folder != nil { groups[title] = folder }
        var patches = found.flatMap { group in group.patches.map { self.about($0, group: group.title) } }
        let known = Set(found.flatMap(\.patches))
        for patch in recent where !known.contains(patch) && FileManager.default.fileExists(atPath: file(of: patch)) {
            patches.append(self.about(patch, group: "Elsewhere"))
        }
        let list: [String: Any] = [
            "patches": patches, "recent": recent, "now": show == nil ? "" : patch, "folders": groups,
        ]
        opener.callAsyncJavaScript(
            "window.openPatch?.(about, again)", arguments: ["about": list, "again": again], in: nil, in: .page)
    }

    func about(_ patch: String, group: String) -> [String: String] {
        let file = self.file(of: patch)
        let inside = project.path + "/"
        let place =
            file.hasPrefix(inside)
            ? String(file.dropFirst(inside.count)) : (file as NSString).abbreviatingWithTildeInPath
        return ["patch": patch, "name": name(of: patch), "where": place, "group": group, "still": still(of: patch)]
    }

    /// Its picture: what it drew when it was last played here, or the one that comes with it. `stills.py` names them.
    func still(of patch: String) -> String {
        let name = String(patch.map { $0.isASCII && ($0.isLetter || $0.isNumber || ".-_".contains($0)) ? $0 : "_" })
        for folder in [".oblique/stills", "projects/stills"] {
            let file = project.appendingPathComponent("\(folder)/\(name).png")
            let about = try? FileManager.default.attributesOfItem(atPath: file.path)
            if let drawn = about?[.modificationDate] as? Date {
                return "\(file.absoluteString)?\(Int(drawn.timeIntervalSince1970))"
            }
        }
        return ""
    }

    func hearOpener(_ message: WKScriptMessage) {
        guard let said = message.body as? [String: Any] else { return }
        if said["ready"] != nil, !opener.isHidden { fillOpener() }
        if said["close"] != nil { hideOpener() }
        if said["browse"] != nil { openPatch() }
        if let folder = said["forget"] as? String {
            folders.removeAll { $0 == folder }
            fillOpener(again: true)
        }
        if let chosen = said["play"] as? String {
            hideOpener()
            open(chosen)
        }
    }

    @objc func openPatch() {
        let panel = NSOpenPanel()
        panel.message = "Choose a patch, or a folder of patches."
        panel.allowedContentTypes = [UTType(filenameExtension: "py")!]
        panel.canChooseDirectories = true
        panel.directoryURL = project.appendingPathComponent("projects")
        panel.beginSheetModal(for: window) { answer in
            guard answer == .OK, let path = panel.url?.path else { return }
            var isFolder: ObjCBool = false
            FileManager.default.fileExists(atPath: path, isDirectory: &isFolder)
            if !isFolder.boolValue {
                if !self.opener.isHidden { self.hideOpener() }
                return self.go(to: self.module(of: path))
            }
            if !(path + "/").hasPrefix(self.project.path + "/projects/"), !self.folders.contains(path) {
                self.folders.append(path)
            }
            self.opener.isHidden ? self.showOpener() : self.fillOpener(again: true)
        }
    }

    @objc func chooseRecent(_ item: NSMenuItem) {
        open(item.representedObject as! String)
    }

    // MARK: Choosing

    // The sounds are there twice: under the button on the page, and in the menu bar, also while no patch plays.
    lazy var soundMenu = choices("Sound")

    func choices(_ title: String) -> NSMenu {
        let menu = NSMenu(title: title)
        menu.delegate = self
        menu.autoenablesItems = false
        return menu
    }

    /// Files come and go while patches are being written, so the menus are made anew when they open.
    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        menu.title == "Sound" ? fillSounds(menu) : fillRecent(menu)
    }

    func fillRecent(_ menu: NSMenu) {
        for patch in recent where FileManager.default.fileExists(atPath: file(of: patch)) {
            add(name(of: patch), patch, #selector(chooseRecent), to: menu)
        }
    }

    func fillSounds(_ menu: NSMenu) {
        add(soundName("patch"), "patch", #selector(chooseSound), to: menu)
        add(soundName("test:groove"), "test:groove", #selector(chooseSound), to: menu)
        add(soundName("test:silence"), "test:silence", #selector(chooseSound), to: menu)
        if sound.hasPrefix("/") {
            add(soundName(sound), sound, #selector(chooseSound), to: menu)
        }
        menu.addItem(.separator())
        add("Choose Track…", nil, #selector(openTrack), to: menu)
    }

    func add(_ title: String, _ value: String?, _ action: Selector, to menu: NSMenu) {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: "")
        item.target = self
        item.representedObject = value
        item.isEnabled = !updating
        item.state = value != nil && [patch, sound].contains(value) ? .on : .off
        menu.addItem(item)
    }

    func soundName(_ sound: String) -> String {
        switch sound {
        case "patch": return "The Patch’s Own Sound"
        case "test:groove": return "Test Groove"
        case "test:silence": return "Silence"
        default: return URL(fileURLWithPath: sound).lastPathComponent
        }
    }

    /// In the order of the list: the patches of the project by folder, then those of the folders that were opened.
    func foundPatches() -> [(title: String, folder: String?, patches: [String])] {
        let modules = patchFiles(in: project.appendingPathComponent("projects").path).filter { !$0.contains(" ") }
            .map(module(of:)).sorted()
        let groups = Dictionary(grouping: modules, by: group(of:))
        let order = ["", "triptych", "studies", "demo", "cookbook"]
        let names = order.filter { groups[$0] != nil } + groups.keys.filter { !order.contains($0) }.sorted()
        var found: [(title: String, folder: String?, patches: [String])] = names.map {
            ($0.isEmpty ? "Patches" : words($0), nil, groups[$0]!)
        }
        for folder in folders {
            let name = (folder as NSString).lastPathComponent
            let taken = found.contains { $0.title == name }
            let title = taken ? (folder as NSString).abbreviatingWithTildeInPath : name
            found.append((title, folder, patchFiles(in: folder).sorted()))
        }
        return found
    }

    /// The files below a folder that hold a patch. In a very large one it stops looking.
    func patchFiles(in folder: String) -> [String] {
        let skipped: Set = ["sketchbook", "node_modules", "venv", "site-packages", "__pycache__"]
        guard
            let files = FileManager.default.enumerator(
                at: URL(fileURLWithPath: folder), includingPropertiesForKeys: nil,
                options: [.skipsHiddenFiles, .skipsPackageDescendants])
        else { return [] }
        var found: [String] = []
        var seen = 0
        while seen < 20_000, found.count < 500, let file = files.nextObject() as? URL {
            seen += 1
            if skipped.contains(file.lastPathComponent) {
                files.skipDescendants()
            } else if file.pathExtension == "py",
                (try? String(contentsOf: file, encoding: .utf8))?.contains("\ndef oblique_patch(") == true
            {
                found.append(file.path)
            }
        }
        return found
    }

    /// A patch of the project goes by its module path, and any other by its file.
    func module(of file: String) -> String {
        let inside = project.path + "/"
        guard file.hasPrefix(inside + "projects/"), !file.contains(" ") else { return file }
        return file.dropFirst(inside.count).dropLast(3).replacingOccurrences(of: "/", with: ".")
    }

    func file(of patch: String) -> String {
        if patch.hasPrefix("/") { return patch }
        return project.appendingPathComponent(patch.replacingOccurrences(of: ".", with: "/") + ".py").path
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
        if patch.hasPrefix("/") {
            let file = URL(fileURLWithPath: patch).deletingPathExtension()
            return file.lastPathComponent == "patch" ? file.deletingLastPathComponent().lastPathComponent : file.lastPathComponent
        }
        let last = parts(of: patch).last ?? patch
        return words(last.hasPrefix("demo_") ? String(last.dropFirst(5)) : last)
    }

    func words(_ name: String) -> String { name.replacingOccurrences(of: "_", with: " ").capitalized }

    @objc func chooseSound(_ item: NSMenuItem) {
        change(to: item.representedObject as! String)
    }

    /// Another sound starts the patch again, from the home screen once the person goes back to it.
    func change(to sound: String) {
        self.sound = sound
        if !atHome { return play() }
        show?.stop()
        fillHome()
    }

    @objc func openTrack() {
        choose(["wav", "flac", "aiff", "aif", "ogg"].compactMap { UTType(filenameExtension: $0) }, from: nil) {
            self.change(to: $0)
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
        }
    }

    /// What the page shows of the app, once it has asked and whenever that changes.
    func tellPage() {
        let about: [String: Any] = [
            "back": !updating && !past.isEmpty, "sound": soundName(sound),
            "fullScreen": window.styleMask.contains(.fullScreen),
        ]
        page.callAsyncJavaScript("window.oblique?.tell(about)", arguments: ["about": about], in: nil, in: .page)
    }

    @objc func openSettings() {
        if !opener.isHidden { hideOpener() }
        atHome
            ? homeScreen.evaluateJavaScript("window.settings?.(); null")
            : page.evaluateJavaScript("window.oblique?.settings(); null")
    }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        switch item.action {
        case #selector(back): return !updating && (atHome ? hasPatch : !past.isEmpty)
        case #selector(openSettings): return atHome || status.isHidden
        case #selector(showLogs): return true
        default: return !updating
        }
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
        background: background, target: self, play: #selector(play), logs: #selector(showLogs),
        patches: #selector(showOpener))

    lazy var window: Window = {
        let window = Window(
            contentRect: NSRect(x: 0, y: 0, width: 1320, height: 860),
            styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView], backing: .buffered, defer: false)
        window.title = "Oblique"  // the page says it, and the Window menu
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.backgroundColor = background
        window.appearance = NSAppearance(named: .darkAqua)
        window.minSize = NSSize(width: 820, height: 500)
        window.tabbingMode = .disallowed
        window.collectionBehavior.insert(.fullScreenPrimary)
        window.isReleasedWhenClosed = false
        for view in [page, status, homeScreen, opener] as [NSView] {
            view.frame = window.contentView!.bounds
            view.autoresizingMask = [.width, .height]
            window.contentView!.addSubview(view)
        }
        window.center()
        window.setFrameAutosaveName("Oblique")
        window.delegate = self
        return window
    }()

    func windowDidResize(_ notification: Notification) { window.placeButtons() }
    func windowDidBecomeKey(_ notification: Notification) { window.placeButtons() }
    func windowDidEnterFullScreen(_ notification: Notification) { tellPage() }
    func windowDidExitFullScreen(_ notification: Notification) {
        window.placeButtons()
        tellPage()
    }

    func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
        guard view === page, !atHome, let show, show.opened, !show.stopping else { return }
        status.isHidden = true
        if opener.isHidden { window.makeFirstResponder(page) }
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
            if self.status.isHidden || self.atHome || !self.opener.isHidden {
                let top = !self.opener.isHidden ? self.opener : self.atHome ? self.homeScreen : self.page
                top.takeSnapshot(with: nil) { image, _ in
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

func submenu(_ title: String, _ menu: NSMenu) -> NSMenuItem {
    let item = NSMenuItem(title: title, action: nil, keyEquivalent: "")
    item.submenu = menu
    return item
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
    item("Settings…", #selector(App.openSettings), ",", target: delegate),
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
    item("Go to Patch…", #selector(App.showOpener), "p", target: delegate),
    item("Open…", #selector(App.openPatch), "o", target: delegate),
    submenu("Open Recent", delegate.choices("Open Recent")),
    .separator(),
    submenu("Sound", delegate.choices("Sound")),
    item("Choose Track…", #selector(App.openTrack), "o", [.command, .shift], target: delegate),
    .separator(),
    item("Close", #selector(NSWindow.performClose(_:)), "w"),
])
addMenu("Edit", [
    item("Copy", #selector(NSText.copy(_:)), "c"),
    item("Select All", #selector(NSText.selectAll(_:)), "a"),
])
addMenu("Go", [
    item("Home", #selector(App.goHome), "h", [.command, .shift], target: delegate),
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
