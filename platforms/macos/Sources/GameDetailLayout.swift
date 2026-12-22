import SwiftUI

/// Matches the section cards, spacing and hierarchy of the GTK and WPF game pages.
struct GameDetailCardStyle: GroupBoxStyle {
    func makeBody(configuration: Configuration) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            configuration.label.font(.system(size: 14, weight: .semibold))
            configuration.content
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(16)
                .background(.background, in: RoundedRectangle(cornerRadius: 12))
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(Color(nsColor: .separatorColor), lineWidth: 1))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
