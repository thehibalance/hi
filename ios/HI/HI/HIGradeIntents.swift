import AppIntents
import Foundation

// MARK: - What Siri and Shortcuts say

enum Spoken {
    static func find(_ entity: CompanyEntity) async -> Company? {
        await APIService.shared.full(Company(name: entity.name, ticker: entity.ticker, composite: nil))
    }

    /// "Costco Wholesale Corporation has a HI Grade of 48 out of 100. The typical company scores 49."
    static func sentence(_ c: Company) -> String {
        guard let score = c.shownScore else { return "\(c.name) is not graded. There is not enough public data yet." }
        let typical = c.graded_median.map { " The typical company scores \(Int($0.rounded()))." } ?? ""
        return "\(c.name) has a HI Grade of \(score) out of 100.\(typical)"
    }

    static func summary(_ c: Company) -> String {
        guard let score = c.shownScore else { return "\(c.name): \(c.statusText.lowercased())" }
        let dims = ["H", "U", "M", "A", "N"].compactMap { d in c.dimension(d).map { "\(d) \(Int($0.rounded()))" } }.joined(separator: " · ")
        return "\(c.name): \(score)/100\n\(dims)\n\(c.coverage_label ?? "")"
    }
}

// MARK: - Get HI Grade Intent (Entity-based — enables "HI Grade Starbucks" directly)

struct GetHIGradeIntent: AppIntent {
    static var title: LocalizedStringResource = "Get HI Grade"
    static var description = IntentDescription(
        "Look up a company's Human Intelligence score",
        categoryName: "HI Grade™"
    )
    static var openAppWhenRun: Bool = false
    
    static var parameterSummary: some ParameterSummary {
        Summary("Get HI Grade for \(\.$company)")
    }
    
    @Parameter(title: "Company", requestValueDialog: "Which company?")
    var company: CompanyEntity
    
    @MainActor
    func perform() async throws -> some IntentResult & ReturnsValue<String> & ProvidesDialog {
        guard let c = await Spoken.find(company) else {
            return .result(value: "Not found", dialog: "I couldn't load a HI Grade for \(company.name).")
        }
        return .result(value: Spoken.summary(c), dialog: IntentDialog(stringLiteral: Spoken.sentence(c)))
    }
}

// MARK: - Quick Score Intent (Entity-based)

struct QuickHIGradeIntent: AppIntent {
    static var title: LocalizedStringResource = "Quick HI Grade"
    static var description = IntentDescription(
        "Quickly check a company's HI Grade score",
        categoryName: "HI Grade™"
    )
    static var openAppWhenRun: Bool = false
    
    static var parameterSummary: some ParameterSummary {
        Summary("Quick score for \(\.$company)")
    }
    
    @Parameter(title: "Company", requestValueDialog: "Company name or ticker?")
    var company: CompanyEntity
    
    @MainActor
    func perform() async throws -> some IntentResult & ProvidesDialog {
        guard let c = await Spoken.find(company) else {
            return .result(dialog: "I couldn't load a HI Grade for \(company.name).")
        }
        return .result(dialog: IntentDialog(stringLiteral: Spoken.sentence(c)))
    }
}

// MARK: - Get HI Grade for App Intent (Bundle ID resolver for automations)

struct GetHIGradeForAppIntent: AppIntent {
    static var title: LocalizedStringResource = "Get HI Grade for App"
    static var description = IntentDescription(
        "Get the HI Grade for the company behind an app",
        categoryName: "HI Grade™"
    )
    static var openAppWhenRun: Bool = false
    
    static var parameterSummary: some ParameterSummary {
        Summary("Get HI Grade for app \(\.$bundleID)")
    }
    
    @Parameter(title: "App Bundle ID", description: "The bundle identifier of the app", requestValueDialog: "Which app's bundle ID?")
    var bundleID: String
    
    @MainActor
    func perform() async throws -> some IntentResult & ReturnsValue<String> & ProvidesDialog {
        guard let ticker = BundleMapping.ticker(for: bundleID) else {
            let appName = BundleMapping.appName(for: bundleID) ?? bundleID
            return .result(
                value: "Unknown",
                dialog: "I don't have a HI Grade mapping for \(appName) yet."
            )
        }
        
        let api = APIService.shared
        guard let company = await api.score(ticker: ticker) else {
            return .result(
                value: "Not found",
                dialog: "Couldn't load HI Grade for ticker \(ticker)."
            )
        }
        
        let appName = BundleMapping.appName(for: bundleID) ?? company.name
        return .result(
            value: "\(appName): \(Spoken.summary(company))",
            dialog: IntentDialog(stringLiteral: "\(appName) is made by \(company.name). \(Spoken.sentence(company))")
        )
    }
}

// MARK: - Search HI Grade (Text-based fallback for Shortcuts)

struct SearchHIGradeIntent: AppIntent {
    static var title: LocalizedStringResource = "Search HI Grade"
    static var description = IntentDescription(
        "Search for a company by name or ticker",
        categoryName: "HI Grade™"
    )
    static var openAppWhenRun: Bool = false
    
    static var parameterSummary: some ParameterSummary {
        Summary("Search HI Grade for \(\.$query)")
    }
    
    @Parameter(title: "Search", requestValueDialog: "Company name or ticker?")
    var query: String
    
    @MainActor
    func perform() async throws -> some IntentResult & ReturnsValue<String> & ProvidesDialog {
        let api = APIService.shared
        let input = query.trimmingCharacters(in: .whitespacesAndNewlines)
        
        var company: Company?
        if input.count <= 5 && input == input.uppercased() {
            company = await api.score(ticker: input)
        }
        if company == nil {
            let results = await api.search(input)
            company = results.first
        }
        
        guard let c = company else {
            return .result(value: "Not found", dialog: "No HI Grade found for \(query).")
        }
        
        return .result(value: Spoken.summary(c), dialog: IntentDialog(stringLiteral: Spoken.sentence(c)))
    }
}
