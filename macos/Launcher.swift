import AppKit

// Finder sends open events before applicationDidFinishLaunching for folder drops.
final class Launcher: NSObject, NSApplicationDelegate {
    private var sessions = [URL: Process]()
    private var picker: NSOpenPanel?
    private var receivedFolders = false

    func applicationWillFinishLaunching(_ notification: Notification) {
        let menu = NSMenu()
        let appMenu = NSMenu(title: "Swing Music")
        let mainItem = NSMenuItem()
        menu.addItem(mainItem)
        mainItem.submenu = appMenu
        appMenu.addItem(withTitle: "Choose Folder…", action: #selector(choose), keyEquivalent: "o").target = self
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Quit Swing Music", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        NSApp.mainMenu = menu
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        if !receivedFolders { choose() }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        choose()
        return false
    }

    @objc func choose() {
        NSApp.activate(ignoringOtherApps: true)
        if let panel = picker {
            panel.makeKeyAndOrderFront(nil)
            return
        }
        let panel = NSOpenPanel()
        picker = panel
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.message = "Choose a music folder to start or a review folder to resume."
        panel.prompt = "Open in Swing Music"
        panel.begin { [self] result in
            picker = nil
            if result == .OK, let url = panel.url { start(url) }
            else if sessions.isEmpty { NSApp.terminate(nil) }
        }
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        receivedFolders = true
        for url in urls { start(url) }
        picker?.cancel(nil)
    }

    private var pages = [URL: URL]()

    private func start(_ url: URL) {
        let folder = url.resolvingSymlinksInPath().standardizedFileURL
        if sessions[folder]?.isRunning == true {
            if let page = pages[folder] { NSWorkspace.shared.open(page) }
            return
        }
        guard let command = Bundle.main.object(forInfoDictionaryKey: "SwingCommand") as? String,
              FileManager.default.isExecutableFile(atPath: command) else {
            showError("Run the macOS installer again from the Swing Music checkout.")
            return
        }
        let task = Process()
        task.executableURL = URL(fileURLWithPath: command)
        task.arguments = ["open", folder.path, "--no-browser"]
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + (env["PATH"] ?? "/usr/bin:/bin")
        task.environment = env
        let output = Pipe()
        task.standardOutput = output
        task.standardError = FileHandle.nullDevice
        task.terminationHandler = { [weak self] finished in
            DispatchQueue.main.async {
                guard let self, self.sessions[folder] === finished else { return }
                self.sessions.removeValue(forKey: folder)
                self.pages.removeValue(forKey: folder)
                if finished.terminationStatus != 0 {
                    self.showError("Could not open \(folder.lastPathComponent). Check folder access and run ./setup in the checkout.")
                } else if self.sessions.isEmpty && self.picker == nil { NSApp.terminate(nil) }
            }
        }
        do {
            try task.run()
            sessions[folder] = task
        } catch {
            showError(error.localizedDescription)
            return
        }
        DispatchQueue.global().async {
            let bytes = output.fileHandleForReading.availableData
            let text = String(decoding: bytes, as: UTF8.self)
            guard let local = text.split(whereSeparator: { $0.isWhitespace }).first(where: { $0.hasPrefix("http://127.0.0.1:") }),
                  let page = URL(string: String(local)), page.host == "127.0.0.1" else { return }
            DispatchQueue.main.async {
                guard self.sessions[folder] === task else { return }
                self.pages[folder] = page
                NSWorkspace.shared.open(page)
            }
        }
    }

    private func showError(_ details: String) {
        let alert = NSAlert()
        alert.messageText = "Swing Music couldn’t open this batch"
        alert.informativeText = details
        alert.runModal()
        if sessions.isEmpty && picker == nil { NSApp.terminate(nil) }
    }
}

let application = NSApplication.shared
let launcher = Launcher()
application.delegate = launcher
application.setActivationPolicy(.regular)
application.run()
