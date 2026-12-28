import SwiftUI

struct WatchlistView: View {
    @Environment(APIService.self) var api
    @Environment(FavoritesManager.self) var favorites
    
    var body: some View {
        NavigationStack {
            List {
                if !favorites.favorites.isEmpty {
                    Section("WATCHLIST") {
                        ForEach(favorites.favorites) { fav in
                            NavigationLink(value: companyFrom(fav)) { favRow(fav) }
                        }
                    }
                }
                if !favorites.recents.isEmpty {
                    Section {
                        ForEach(favorites.recents) { rec in
                            NavigationLink(value: companyFrom(rec)) { favRow(rec) }
                        }
                    } header: {
                        HStack {
                            Text("RECENTLY VIEWED")
                            Spacer()
                            Button("Clear") { favorites.clearRecents() }.font(.system(size: 12))
                        }
                    }
                }
                if favorites.favorites.isEmpty && favorites.recents.isEmpty {
                    Section {
                        VStack(spacing: 12) {
                            Text("⭐").font(.system(size: 40))
                            Text("No companies saved yet")
                                .font(.system(size: 16, weight: .semibold))
                                .foregroundColor(.hiNavy)
                            Text("Search for a company and tap the star to add it.")
                                .font(.system(size: 13))
                                .foregroundColor(.secondary)
                                .multilineTextAlignment(.center)
                        }.frame(maxWidth: .infinity).padding(.vertical, 40)
                    }
                }
                Section { Disclaimer().listRowBackground(Color.clear) }
            }
            .listStyle(.insetGrouped)
            .navigationTitle("Watchlist")
            .task { await refreshScores() }
            .navigationBarTitleDisplayMode(.large)
            .navigationDestination(for: Company.self) { CompanyDetailView(company: $0) }
        }
    }
    
    private func favRow(_ fav: FavoritesManager.FavoriteCompany) -> some View {
        HStack(spacing: 12) {
            ScoreCircle(score: fav.shownScore, isGold: fav.isGold, size: 38)
            VStack(alignment: .leading, spacing: 2) {
                Text(NameNormalizer.display(fav.company))
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundColor(.hiNavy)
                if let t = fav.ticker, !t.isEmpty {
                    Text(t).font(.system(size: 11)).foregroundColor(.secondary)
                }
            }
            Spacer()
            if fav.shownScore == nil {
                Text("No score yet").font(.system(size: 11)).foregroundColor(.secondary)
            }
        }
    }

    private func companyFrom(_ fav: FavoritesManager.FavoriteCompany) -> Company {
        Company(name: fav.company, ticker: fav.ticker, composite: fav.composite, isGold: fav.isGold)
    }

    private func refreshScores() async {
        for fav in favorites.favorites {
            if let c = await api.full(companyFrom(fav)) { favorites.refresh(c) }
        }
    }
}
