import AppIntents
import Foundation

// MARK: - Company Entity

struct CompanyEntity: AppEntity {
    static var typeDisplayRepresentation = TypeDisplayRepresentation(name: "Company")
    static var defaultQuery = CompanyEntityQuery()
    
    var id: String
    
    @Property(title: "Company Name")
    var name: String
    
    @Property(title: "Ticker")
    var ticker: String
    
    @Property(title: "Score")
    var score: Int
    
    @Property(title: "Is Gold")
    var isGold: Bool
    
    var displayRepresentation: DisplayRepresentation {
        let subtitle = score == 0 ? "No score yet" : isGold ? "Gold · \(score)/100" : "\(score)/100"
        return DisplayRepresentation(
            title: "\(name)",
            subtitle: "\(subtitle)"
        )
    }
    
    init(id: String, name: String, ticker: String, score: Int, isGold: Bool) {
        self.id = id
        self.name = name
        self.ticker = ticker
        self.score = score
        self.isGold = isGold
    }
    
    init(from company: Company) {
        self.id = company.id
        self.name = company.name
        self.ticker = company.ticker ?? ""
        self.score = company.shownScore ?? 0      // 0 means no score; displayRepresentation says so
        self.isGold = company.hi_balanced == true
    }
}

// MARK: - Lightweight API helper for entity queries (no cache)

private enum HIFetch {
    static func score(ticker: String) async -> Company? {
        try? await HIAPI.get(Company.self, "/score/ticker/\(HIAPI.encode(ticker))")
    }

    static func search(_ query: String) async -> [Company] {
        (try? await HIAPI.get(SearchResponse.self, "/search?q=\(HIAPI.encode(query))&limit=10"))?.results ?? []
    }

    static func top(limit: Int = 20) async -> [Company] {
        (try? await HIAPI.get(TopBottomResponse.self, "/grades/top?limit=\(limit)"))?.results ?? []
    }
}

// MARK: - Entity Query

struct CompanyEntityQuery: EntityQuery {
    
    func entities(for identifiers: [String]) async throws -> [CompanyEntity] {
        var results: [CompanyEntity] = []
        
        for id in identifiers {
            if let company = await HIFetch.score(ticker: id.uppercased()) {
                results.append(CompanyEntity(from: company))
            } else {
                let search = await HIFetch.search(id)
                if let first = search.first {
                    if let ticker = first.ticker, !ticker.isEmpty, let full = await HIFetch.score(ticker: ticker) {
                        results.append(CompanyEntity(from: full))
                    } else {
                        results.append(CompanyEntity(from: first))
                    }
                }
            }
        }
        return results
    }
    
    func suggestedEntities() async throws -> [CompanyEntity] {
        let top = await HIFetch.top(limit: 20)
        return top.compactMap { c in
            c.shownScore == nil ? nil : CompanyEntity(from: c)
        }
    }
}

// MARK: - String Search Extension

extension CompanyEntityQuery: EntityStringQuery {
    
    func entities(matching string: String) async throws -> [CompanyEntity] {
        let input = string.trimmingCharacters(in: .whitespacesAndNewlines)
        
        if input.count <= 5 && input == input.uppercased() {
            if let company = await HIFetch.score(ticker: input) {
                return [CompanyEntity(from: company)]
            }
        }
        
        let results = await HIFetch.search(input)
        return results.prefix(8).map { CompanyEntity(from: $0) }
    }
}
