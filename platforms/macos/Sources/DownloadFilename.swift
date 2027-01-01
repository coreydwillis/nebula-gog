import Foundation

func safeDownloadFilename(_ raw: String?, fallback: String) -> String {
    let decoded = (raw ?? "").removingPercentEncoding ?? (raw ?? "")
    let name = decoded.replacingOccurrences(of: "\\", with: "/")
        .components(separatedBy: "/").last?.trimmingCharacters(in: CharacterSet(charactersIn: " ")) ?? ""
    let stem = name.components(separatedBy: ".")[0].trimmingCharacters(in: CharacterSet(charactersIn: " ")).uppercased()
    let reserved = stem.range(of: #"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])$"#, options: .regularExpression) != nil
    let invalid = name.unicodeScalars.contains { CharacterSet.controlCharacters.contains($0) || "<>:\"|?*".unicodeScalars.contains($0) }
    guard !name.isEmpty, !name.hasSuffix("."), !name.hasSuffix(" "), !reserved, !invalid, name.utf8.count <= 200 else {
        return fallback
    }
    return name
}
