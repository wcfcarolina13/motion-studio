// Person matte for a talking-head clip, using Apple Vision (on-device, free).
// Usage: matte <in.mov> <W> <H> [fast|balanced|accurate]  -> raw 8-bit gray frames (W x H) on stdout.
// Pipe into ffmpeg: ... | ffmpeg -f rawvideo -pix_fmt gray -s WxH -r FPS -i - mask.mp4
import AVFoundation
import Vision
import CoreImage
import Foundation

let args = CommandLine.arguments
guard args.count >= 4 else { FileHandle.standardError.write("usage: matte in.mov W H [quality]\n".data(using: .utf8)!); exit(2) }
let url = URL(fileURLWithPath: args[1]); let W = Int(args[2])!, H = Int(args[3])!
let q = args.count > 4 ? args[4] : "accurate"
let asset = AVURLAsset(url: url)
let track = asset.tracks(withMediaType: .video)[0]
let reader = try! AVAssetReader(asset: asset)
let out = AVAssetReaderTrackOutput(track: track, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
out.alwaysCopiesSampleData = false
reader.add(out); reader.startReading()
let req = VNGeneratePersonSegmentationRequest()
req.qualityLevel = q == "fast" ? .fast : (q == "balanced" ? .balanced : .accurate)
req.outputPixelFormat = kCVPixelFormatType_OneComponent8
let ctx = CIContext(options: [.useSoftwareRenderer: false])
let cs = CGColorSpaceCreateDeviceGray()
var buf = [UInt8](repeating: 0, count: W * H)
let stdout = FileHandle.standardOutput
var n = 0
while let sb = out.copyNextSampleBuffer() {
    guard let pb = CMSampleBufferGetImageBuffer(sb) else { continue }
    let h = VNImageRequestHandler(cvPixelBuffer: pb, options: [:])
    try? h.perform([req])
    if let m = req.results?.first?.pixelBuffer {
        var img = CIImage(cvPixelBuffer: m)
        img = img.transformed(by: CGAffineTransform(scaleX: CGFloat(W) / img.extent.width, y: CGFloat(H) / img.extent.height))
        img = img.applyingFilter("CIGaussianBlur", parameters: ["inputRadius": 1.5]).cropped(to: CGRect(x: 0, y: 0, width: W, height: H))
        ctx.render(img, toBitmap: &buf, rowBytes: W, bounds: CGRect(x: 0, y: 0, width: W, height: H), format: .L8, colorSpace: cs)
    }
    buf.withUnsafeBufferPointer { stdout.write(Data(buffer: $0)) }
    n += 1
    if n % 300 == 0 { FileHandle.standardError.write("matte \(n)\n".data(using: .utf8)!) }
}
FileHandle.standardError.write("matte done \(n) frames\n".data(using: .utf8)!)
