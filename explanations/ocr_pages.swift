// OCR public PDF excerpts when their embedded font lacks a reliable Unicode map.
import Foundation
import Vision
import ImageIO
for filename in CommandLine.arguments.dropFirst() {
    let url = URL(fileURLWithPath: filename)
    let handler = VNImageRequestHandler(url: url, options: [:])
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["en-US"]
    request.usesLanguageCorrection = true
    try handler.perform([request])
    let text = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined(separator: "\n")
    try text.write(to: url.deletingPathExtension().appendingPathExtension("txt"), atomically: true, encoding: .utf8)
}
