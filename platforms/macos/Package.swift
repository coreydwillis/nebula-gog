// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "Nebula",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "Nebula", targets: ["Nebula"])
    ],
    targets: [
        .executableTarget(
            name: "Nebula",
            path: "Sources"
        )
    ]
)
