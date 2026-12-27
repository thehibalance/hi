import Foundation

enum NameNormalizer {
    /// The company's name as the website shows it, without the SEC's state suffix: "NORTHROP GRUMMAN CORP /DE/".
    /// It no longer changes capitals: that turned KBR into Kbr and Incorporated into Inc.orporated.
    static func display(_ raw: String) -> String {
        raw.replacingOccurrences(of: #"(?<! A)\s*/[A-Za-z]{0,3}/?\s*$"#, with: "", options: .regularExpression)
    }
}
