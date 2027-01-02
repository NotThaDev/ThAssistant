import Foundation

/// What tha_computer.py writes, cut into lines. It has no interface, so test_status.swift can run it.
struct Lines {
    /// The question of `pair`: it has no end of line, so it counts as a line as soon as it is complete.
    static let codePrompt = "Code on the board: "
    private var buffer = Data()

    mutating func add(_ data: Data) -> [String] {
        buffer += data
        var lines: [String] = []
        while true {
            if buffer.starts(with: Data(Self.codePrompt.utf8)) {
                lines.append(Self.codePrompt)
                buffer = Data(buffer.dropFirst(Self.codePrompt.utf8.count))
            } else if let end = buffer.firstIndex(of: 0x0A) {
                lines.append(String(decoding: buffer[..<end], as: UTF8.self))
                buffer = Data(buffer[buffer.index(after: end)...])
            } else {
                return lines
            }
        }
    }
}

/// The state of `run`, from its log lines. test_tha_computer.py checks that the program still writes these texts.
struct Status: Equatable {
    var connected = false
    var refused = false
    var permissionMissing = false

    mutating func read(_ line: String) {
        if line.hasSuffix(" Connected.") {
            connected = true
            refused = false
        } else if line.contains("Connection closed.") || line.contains("Connection failed: ") {
            connected = false
        } else if line.contains("Pair the computer again.") {
            connected = false
            refused = true
        } else if line.contains("Permission: ") {
            permissionMissing = line.hasSuffix("missing")
        }
    }
}
