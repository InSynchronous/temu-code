import Cocoa
import Foundation

// Menu bar toggle for the TemuBot LaunchAgents (dashboard, harness, agent).
// Start bootstraps the three ai.dispatch.* services and unpauses the agent.
// Stop pauses the agent first, then boots the services out.

enum ToggleState {
    case stopped
    case running(paused: Bool, model: String?)
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private var statusItem: NSStatusItem!
    private var menu: NSMenu!
    private var headerItem: NSMenuItem!
    private var startItem: NSMenuItem!
    private var stopItem: NSMenuItem!
    private var restartItem: NSMenuItem!
    private var dashItem: NSMenuItem!
    private var timer: Timer?
    private var state: ToggleState = .stopped

    private let labels = ["ai.dispatch.dashboard", "ai.dispatch.harness", "ai.dispatch.agent"]
    private let uid = Int(getuid())
    private let statusURL = "http://127.0.0.1:8792/api/agent/status"
    private let healthURL = "http://127.0.0.1:8792/health"
    private let pauseURL = "http://127.0.0.1:8792/api/agent/pause"

    func applicationDidFinishLaunching(_ notification: Notification) {
        let others = NSRunningApplication.runningApplications(withBundleIdentifier: "ai.temubot.toggle")
        if others.count > 1 {
            NSApp.terminate(nil)
            return
        }
        NSApp.setActivationPolicy(.accessory)
        buildMenu()
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            button.title = "TemuBot"
            button.imagePosition = .imageLeading
            let shadow = NSShadow()
            shadow.shadowColor = NSColor.black.withAlphaComponent(0.45)
            shadow.shadowBlurRadius = 2
            shadow.shadowOffset = NSSize(width: 0, height: -1)
            button.attributedTitle = NSAttributedString(string: "TemuBot", attributes: [
                .foregroundColor: NSColor.white,
                .font: NSFont.systemFont(ofSize: NSFont.systemFontSize, weight: .medium),
                .shadow: shadow,
            ])
        }
        statusItem.menu = menu
        refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in
            self?.refresh()
        }
    }

    // MARK: - Menu

    private func buildMenu() {
        menu = NSMenu()
        menu.delegate = self

        headerItem = NSMenuItem(title: "Status: Checking", action: nil, keyEquivalent: "")
        headerItem.isEnabled = false
        menu.addItem(headerItem)
        menu.addItem(NSMenuItem.separator())

        startItem = NSMenuItem(title: "Start TemuBot", action: #selector(startTapped), keyEquivalent: "")
        startItem.target = self
        menu.addItem(startItem)

        stopItem = NSMenuItem(title: "Stop TemuBot", action: #selector(stopTapped), keyEquivalent: "")
        stopItem.target = self
        menu.addItem(stopItem)

        restartItem = NSMenuItem(title: "Restart", action: #selector(restartTapped), keyEquivalent: "")
        restartItem.target = self
        menu.addItem(restartItem)

        menu.addItem(NSMenuItem.separator())

        dashItem = NSMenuItem(title: "Open Dashboard", action: #selector(openDashboard), keyEquivalent: "")
        dashItem.target = self
        menu.addItem(dashItem)

        menu.addItem(NSMenuItem.separator())

        let quitItem = NSMenuItem(title: "Quit Toggle App", action: #selector(quitTapped), keyEquivalent: "q")
        quitItem.target = self
        menu.addItem(quitItem)
    }

    func menuWillOpen(_ menu: NSMenu) {
        updateItems()
    }

    private func updateItems() {
        let running: Bool
        switch state {
        case .stopped:
            running = false
        case .running:
            running = true
        }
        startItem.isEnabled = !running
        stopItem.isEnabled = running
        restartItem.isEnabled = running
        dashItem.isEnabled = running
    }

    // MARK: - Actions

    @objc private func startTapped() {
        headerItem.title = "Status: Starting"
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            self?.performStart()
            self?.refresh()
        }
    }

    @objc private func stopTapped() {
        headerItem.title = "Status: Stopping"
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            self?.performStop()
            self?.refresh()
        }
    }

    @objc private func restartTapped() {
        headerItem.title = "Status: Restarting"
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            self?.performStop()
            Thread.sleep(forTimeInterval: 1)
            self?.performStart()
            self?.refresh()
        }
    }

    @objc private func openDashboard() {
        if let url = URL(string: "http://127.0.0.1:8789") {
            NSWorkspace.shared.open(url)
        }
    }

    @objc private func quitTapped() {
        NSApp.terminate(nil)
    }

    // MARK: - Service control

    private func performStart() {
        for label in labels {
            let plist = NSHomeDirectory() + "/Library/LaunchAgents/\(label).plist"
            _ = runCmd(["bootstrap", "gui/\(uid)", plist])
        }
        for _ in 0..<20 {
            if httpJSON(healthURL, method: "GET") != nil {
                break
            }
            Thread.sleep(forTimeInterval: 0.5)
        }
        _ = httpJSON(pauseURL, method: "POST", body: ["paused": false])
    }

    private func performStop() {
        _ = httpJSON(pauseURL, method: "POST", body: ["paused": true])
        for label in labels.reversed() {
            _ = runCmd(["bootout", "gui/\(uid)/\(label)"])
        }
    }

    private func fetchState() -> ToggleState {
        if runCmd(["print", "gui/\(uid)/ai.dispatch.agent"]) != 0 {
            return .stopped
        }
        if let dict = httpJSON(statusURL, method: "GET") {
            let paused = dict["paused"] as? Bool ?? true
            let model = dict["model"] as? String
            return .running(paused: paused, model: model)
        }
        return .running(paused: true, model: nil)
    }

    private func refresh() {
        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            let newState = self.fetchState()
            DispatchQueue.main.async { [weak self] in
                self?.state = newState
                self?.applyState()
            }
        }
    }

    private func applyState() {
        let button = statusItem?.button
        let color: NSColor
        switch state {
        case .stopped:
            color = .systemGray
            button?.toolTip = "TemuBot: stopped"
            headerItem.title = "Status: Stopped"
        case .running(let paused, let model):
            if paused {
                color = .systemOrange
                button?.toolTip = "TemuBot: paused"
                headerItem.title = "Status: Paused (services running)"
            } else {
                color = .systemGreen
                button?.toolTip = "TemuBot: running"
                if let model = model {
                    headerItem.title = "Status: Running (\(model))"
                } else {
                    headerItem.title = "Status: Running"
                }
            }
        }
        button?.contentTintColor = color
        button?.image = symbolImage(color: color)
        updateItems()
    }

    private func symbolImage(color: NSColor) -> NSImage? {
        guard let base = NSImage(systemSymbolName: "circle.fill", accessibilityDescription: "TemuBot status") else { return nil }
        let config = NSImage.SymbolConfiguration(pointSize: 12, weight: .regular)
            .applying(NSImage.SymbolConfiguration(paletteColors: [color]))
        return base.withSymbolConfiguration(config)
    }

    // MARK: - Helpers

    @discardableResult
    private func runCmd(_ args: [String]) -> Int32 {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/launchctl")
        process.arguments = args
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        do {
            try process.run()
        } catch {
            return -1
        }
        _ = pipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        return process.terminationStatus
    }

    private func readToken() -> String? {
        let path = NSHomeDirectory() + "/.dispatch/agent/agent.token"
        guard let raw = try? String(contentsOfFile: path, encoding: .utf8) else { return nil }
        let token = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        return token.isEmpty ? nil : token
    }

    private func httpJSON(_ urlString: String, method: String, body: [String: Any]? = nil) -> [String: Any]? {
        guard let url = URL(string: urlString) else { return nil }
        var request = URLRequest(url: url, timeoutInterval: 5)
        request.httpMethod = method
        if let token = readToken() {
            request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        }
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let body = body, let data = try? JSONSerialization.data(withJSONObject: body) {
            request.httpBody = data
        }
        let semaphore = DispatchSemaphore(value: 0)
        var result: [String: Any]?
        URLSession.shared.dataTask(with: request) { data, _, _ in
            if let data = data, let json = try? JSONSerialization.jsonObject(with: data) {
                result = json as? [String: Any]
            }
            semaphore.signal()
        }.resume()
        semaphore.wait()
        return result
    }
}

let delegate = AppDelegate()
NSApplication.shared.delegate = delegate
NSApplication.shared.run()
