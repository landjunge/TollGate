import AppKit

final class FamilyMagnetToolbar: NSObject, NSToolbarDelegate {
    private static let identifier = NSToolbarItem.Identifier("FamilyWindowMagnet")
    private static let green = NSColor(name: nil) { appearance in
        appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
            ? NSColor(srgbRed: 123.0 / 255, green: 218.0 / 255, blue: 167.0 / 255, alpha: 1)
            : NSColor(srgbRed: 36.0 / 255, green: 105.0 / 255, blue: 67.0 / 255, alpha: 1)
    }
    private let magnet: FamilyWindowMagnet
    private let button = NSButton()
    private let german = Locale.preferredLanguages.first?.hasPrefix("de") == true

    init(window: NSWindow) {
        let start = (NSScreen.main ?? NSScreen.screens.first)?.visibleFrame ?? window.frame
        magnet = FamilyWindowMagnet(window: window, initialFrame: start,
                                    hasPeers: FamilyWindowMagnet.hasRunningPeers())
        super.init()
        button.image = FamilyWindowMagnet.icon
        button.imagePosition = .imageOnly
        button.bezelStyle = .toolbar
        button.setButtonType(.pushOnPushOff)
        button.target = self
        button.action = #selector(toggle)
        button.setAccessibilityLabel(german ? "Magnetmodus" : "Magnet mode")
        magnet.onStateChange = { [weak self] _ in self?.updateButton() }

        let toolbar = NSToolbar(identifier: "FamilyWindowToolbar")
        toolbar.delegate = self
        toolbar.displayMode = .iconOnly
        toolbar.centeredItemIdentifier = Self.identifier
        window.toolbar = toolbar
        window.toolbarStyle = .unifiedCompact
        updateButton()
    }

    private func updateButton() {
        let enabled = magnet.state?.enabled == true
        button.isEnabled = magnet.state != nil
        button.state = enabled ? .on : .off
        button.contentTintColor = enabled ? Self.green : .secondaryLabelColor
        if !button.isEnabled {
            button.toolTip = german ? "Magnetmodus nicht verfügbar" : "Magnet mode unavailable"
        } else if enabled {
            button.toolTip = german ? "Magnetmodus ausschalten" : "Turn magnet mode off"
        } else {
            button.toolTip = german ? "Magnetmodus einschalten" : "Turn magnet mode on"
        }
        button.setAccessibilityHelp(button.toolTip)
        button.setAccessibilityValue(german ? (enabled ? "Aktiv" : "Aus") : (enabled ? "On" : "Off"))
    }

    @objc private func toggle() { magnet.toggle() }

    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [.flexibleSpace, Self.identifier, .flexibleSpace]
    }

    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        toolbarDefaultItemIdentifiers(toolbar)
    }

    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier identifier: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar: Bool) -> NSToolbarItem? {
        guard identifier == Self.identifier else { return nil }
        let item = NSToolbarItem(itemIdentifier: identifier)
        item.label = german ? "Magnetmodus" : "Magnet mode"
        item.view = button
        return item
    }
}

enum FamilyFocusOutcome: String {
    case focused, failed, uncertain, missing
}

@MainActor
func focusFamilyProduct(_ product: String) async -> FamilyFocusOutcome {
    guard let identifier = FamilyWindowMagnet.bundleIDs[product] else { return .failed }
    let registered = NSWorkspace.shared.urlForApplication(withBundleIdentifier: identifier)
    let running = NSRunningApplication.runningApplications(withBundleIdentifier: identifier)
        .filter { !$0.isTerminated }
        .compactMap(\.bundleURL)
    guard ([registered].compactMap { $0 } + running).contains(where: {
        Bundle(url: $0)?.bundleIdentifier == identifier
    }) else { return .missing }
    let opened = await withCheckedContinuation { result in
        FamilyWindowMagnet.focus(product) { result.resume(returning: $0) }
    }
    guard opened else { return .uncertain }
    let deadline = ProcessInfo.processInfo.systemUptime + 2
    repeat {
        if NSWorkspace.shared.frontmostApplication?.bundleIdentifier == identifier { return .focused }
        try? await Task.sleep(nanoseconds: 50_000_000)
    } while ProcessInfo.processInfo.systemUptime < deadline
    return .uncertain
}
