// Tha for Mac: the menu, the pairing window, and the two commands of tha_computer.py that do the work.
import AppKit
import ServiceManagement
import SwiftUI

private let home = FileManager.default.homeDirectoryForCurrentUser
private let configFile = home.appending(path: "Library/Application Support/Tha/computer.json")
private let logFile = home.appending(path: "Library/Logs/tha-computer.log")

/// One run of tha_computer.py. `onLine` gets its output, `onExit` comes after the last line, both on the main thread.
final class Program {
    private let process = Process()
    private let input = Pipe()  // kept open: with --with-parent the program ends when it closes

    init(_ arguments: [String], onLine: @escaping (String) -> Void, onExit: @escaping (Int32) -> Void) throws {
        let resources = Bundle.main.resourceURL!
        process.executableURL = resources.appending(path: "python/bin/python3.13")
        // -B: a cache written inside the app would break its signature.
        process.arguments = ["-I", "-B", "-u", resources.appending(path: "tha_computer.py").path] + arguments
        let output = Pipe()
        process.standardInput = input
        process.standardOutput = output
        process.standardError = output
        var lines = Lines()
        output.fileHandleForReading.readabilityHandler = { [process] handle in
            let data = handle.availableData
            guard data.isEmpty else {
                let new = lines.add(data)
                DispatchQueue.main.async { new.forEach(onLine) }
                return
            }
            handle.readabilityHandler = nil
            process.waitUntilExit()
            let code = process.terminationStatus
            DispatchQueue.main.async { onExit(code) }
        }
        try process.run()
    }

    func send(_ line: String) {
        try? input.fileHandleForWriting.write(contentsOf: Data((line + "\n").utf8))
    }

    func stop() {
        if process.isRunning { process.terminate() }
    }
}

final class Model: ObservableObject {
    enum Step: Equatable { case address, connecting, code, checking, done(String) }

    /// Elsewhere macOS can run a temporary copy, and the start at login would break.
    let installed = ["/Applications/", home.path + "/Applications/"].contains { Bundle.main.bundlePath.hasPrefix($0) }

    @Published var status = Status()
    @Published var pairedServer: String?
    @Published var step = Step.address
    @Published var error = ""
    @Published var startsAtLogin = SMAppService.mainApp.status == .enabled

    private var runner: Program?
    private var pairing: Program?
    private var attempt = 0  // the output of an older pairing is ignored
    private var log: FileHandle?

    var summary: String {
        guard let pairedServer else { return "Not paired" }
        if status.refused { return "Pair again: the server changed or removed this Mac" }
        return status.connected ? "Connected to \(pairedServer)" : "Connecting to \(pairedServer)…"
    }

    func start() {
        guard installed else { return }
        removeDeveloperInstall()
        FileManager.default.createFile(atPath: logFile.path, contents: nil)  // the log starts again with the app
        log = try? FileHandle(forWritingTo: logFile)
        readConfig()
        run()
    }

    func stop() {
        pairing?.stop()
        runner?.stop()
    }

    // MARK: the connection

    private func readConfig() {
        let data = (try? Data(contentsOf: configFile)) ?? Data()
        let config = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        pairedServer = config?["token"] is String ? config?["server"] as? String : nil
    }

    private func run() {
        guard runner == nil, pairing == nil, pairedServer != nil else { return }
        status = Status()
        runner = try? Program(["run", "--with-parent"], onLine: { [weak self] line in
            self?.write(line)
            self?.status.read(line)
        }, onExit: { [weak self] _ in
            self?.runner = nil
            self?.status.connected = false
            self?.runLater()
        })
        if runner == nil { runLater() }
    }

    private func runLater() {
        DispatchQueue.main.asyncAfter(deadline: .now() + 10) { [weak self] in self?.run() }
    }

    private func write(_ line: String) {
        try? log?.write(contentsOf: Data((line + "\n").utf8))
    }

    /// The LaunchAgent of install.sh: two programs with the same pairing would disconnect each other.
    private func removeDeveloperInstall() {
        let agent = home.appending(path: "Library/LaunchAgents/com.thassistant.computer.plist")
        guard FileManager.default.fileExists(atPath: agent.path) else { return }
        let launchctl = Process()
        launchctl.executableURL = URL(filePath: "/bin/launchctl")
        launchctl.arguments = ["bootout", "gui/\(getuid())/com.thassistant.computer"]
        try? launchctl.run()
        launchctl.waitUntilExit()
        try? FileManager.default.removeItem(at: agent)
    }

    // MARK: the pairing

    func connect(to server: String) {
        let firstTime = pairedServer == nil
        error = ""
        step = .connecting
        attempt += 1
        let mine = attempt
        var last = ""
        do {
            pairing = try Program(["pair", server], onLine: { [weak self] line in
                guard let self, self.attempt == mine else { return }
                if line == Lines.codePrompt {
                    self.error = last
                    self.step = .code
                }
                last = line == Lines.codePrompt ? "" : line
            }, onExit: { [weak self] code in
                guard let self, self.attempt == mine else { return }  // the window was closed
                self.pairing = nil
                if code == 0 {
                    self.step = .done(last)
                    if firstTime { self.setStartsAtLogin(true) }
                } else {
                    self.step = .address
                    self.error = last
                    if last.hasPrefix("Could not reach the server") {
                        self.error += " If macOS asked about the local network, allow it and try again."
                    }
                }
                self.readConfig()
                self.run()
            })
            runner?.stop()  // it starts again with the new pairing
        } catch {
            step = .address
            self.error = "The program inside the app does not start. Download Tha again."
        }
    }

    func send(code: String) {
        step = .checking
        pairing?.send(code)
    }

    func cancelPairing() {
        attempt += 1
        pairing?.stop()
        pairing = nil
        step = .address
        error = ""
        run()
    }

    func setStartsAtLogin(_ on: Bool) {
        do {
            try on ? SMAppService.mainApp.register() : SMAppService.mainApp.unregister()
        } catch {
            write("Start at login: \(error.localizedDescription)")
        }
        startsAtLogin = SMAppService.mainApp.status == .enabled
        if on, !startsAtLogin { SMAppService.openSystemSettingsLoginItems() }
    }
}

struct PairingView: View {
    @ObservedObject var model: Model
    let close: () -> Void
    @State private var server = "localhost"
    @State private var code = ""
    @FocusState private var focused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if !model.installed {
                Text("Move Tha to Applications, then open it from there.").font(.headline)
            } else {
                switch model.step {
                case .address, .connecting: address
                case .code, .checking: codeEntry
                case .done(let text): done(text)
                }
            }
        }
        .padding(24)
        .frame(width: 380, alignment: .leading)
        .onAppear { server = model.pairedServer ?? "localhost" }
    }

    @ViewBuilder private var address: some View {
        Text("Where is Tha's server?").font(.headline)
        TextField("Server address", text: $server).onSubmit(connect)
        Text("On the Mac that runs the server, leave localhost. On another one, write its name, such as my-mac.local.")
            .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        errorText
        HStack {
            Spacer()
            if model.step == .connecting { ProgressView().controlSize(.small) }
            Button("Connect", action: connect).keyboardShortcut(.defaultAction)
        }
        .disabled(model.step == .connecting || server.trimmed.isEmpty)
    }

    @ViewBuilder private var codeEntry: some View {
        Text("Type the code on Tha's screen").font(.headline)
        TextField("8 digits", text: $code)
            .font(.system(.title, design: .monospaced))
            .focused($focused)
            .onAppear { code = ""; focused = true }
            .onChange(of: code) { code = String(code.filter { ("0"..."9").contains($0) }.prefix(8)) }
            .onSubmit(send)
        errorText
        HStack {
            Spacer()
            if model.step == .checking { ProgressView().controlSize(.small) }
            Button("Pair", action: send).keyboardShortcut(.defaultAction)
        }
        .disabled(model.step == .checking || code.count != 8)
    }

    @ViewBuilder private func done(_ text: String) -> some View {
        Text(text).font(.headline)
        Text("Tha is in the menu bar. If macOS asks to control System Events, allow it: restarting and shutting down need it.")
            .fixedSize(horizontal: false, vertical: true)
        HStack {
            Spacer()
            Button("Done", action: close).keyboardShortcut(.defaultAction)
        }
    }

    @ViewBuilder private var errorText: some View {
        if !model.error.isEmpty {
            Text(model.error).foregroundStyle(.red).fixedSize(horizontal: false, vertical: true)
        }
    }

    private func connect() {
        guard model.step == .address, !server.trimmed.isEmpty else { return }
        model.connect(to: server.trimmed)
    }

    private func send() {
        guard model.step == .code, code.count == 8 else { return }
        model.send(code: code)
        code = ""
    }
}

private extension String {
    var trimmed: String { trimmingCharacters(in: .whitespacesAndNewlines) }
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    let model = Model()
    private var window: NSWindow?

    func applicationDidFinishLaunching(_ notification: Notification) {
        signal(SIGPIPE, SIG_IGN)  // the program can end while the code is being sent
        model.start()
        if model.pairedServer == nil { showWindow() }
    }

    func applicationWillTerminate(_ notification: Notification) {
        model.stop()
    }

    /// Tha opened again from Applications: without this nothing would happen.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        showWindow()
        return false
    }

    func showWindow() {
        if window == nil {
            let view = PairingView(model: model) { [weak self] in self?.window?.close() }
            let new = NSWindow(contentViewController: NSHostingController(rootView: view))
            new.title = "Tha"
            new.styleMask = [.titled, .closable]
            new.isReleasedWhenClosed = false
            new.delegate = self
            new.center()
            window = new
        }
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
    }

    func windowWillClose(_ notification: Notification) {
        window = nil
        model.cancelPairing()
        if !model.installed { NSApp.terminate(nil) }
    }
}

struct Menu: View {
    @ObservedObject var model: Model
    let pair: () -> Void

    var body: some View {
        Text(model.summary)
        if model.status.permissionMissing {
            Button("Permission missing: open System Settings") {
                NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation")!)
            }
        }
        Divider()
        Button("Pair with a server…", action: pair)
        Toggle("Start at login", isOn: Binding(get: { model.startsAtLogin }, set: model.setStartsAtLogin))
        Button("Open the log") { NSWorkspace.shared.open(logFile) }
        Divider()
        Button("Quit Tha") { NSApp.terminate(nil) }.keyboardShortcut("q")
    }
}

/// Its own view, so the icon follows the state.
struct MenuIcon: View {
    @ObservedObject var model: Model

    var body: some View {
        Image(systemName: model.status.connected ? "face.smiling" : "face.dashed")
            .accessibilityLabel("Tha: " + model.summary)
    }
}

@main
struct ThaApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate

    var body: some Scene {
        MenuBarExtra {
            Menu(model: delegate.model, pair: delegate.showWindow)
        } label: {
            MenuIcon(model: delegate.model)
        }
    }
}
