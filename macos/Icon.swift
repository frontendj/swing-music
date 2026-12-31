import AppKit

// Draw every Dock and Finder size from the same geometry.
func color(_ rgb: Int, _ alpha: CGFloat = 1) -> NSColor {
    NSColor(srgbRed: CGFloat(rgb >> 16)/255, green: CGFloat(rgb >> 8 & 255)/255,
            blue: CGFloat(rgb & 255)/255, alpha: alpha)
}

func draw(_ size: Int) -> Data {
    let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size,
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    let ctx = NSGraphicsContext(bitmapImageRep: bitmap)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = ctx
    defer { NSGraphicsContext.restoreGraphicsState() }
    let scale = CGFloat(size)/1024
    ctx.cgContext.scaleBy(x: scale, y: scale)
    func gradient(_ path: NSBezierPath, _ colors: [Int], _ angle: CGFloat = -75) {
        NSGradient(colors: colors.map {color($0)})!.draw(in:path,angle:angle)
    }
    func circle(_ r: CGFloat) -> NSBezierPath {
        NSBezierPath(ovalIn:NSRect(x:512-r,y:512-r,width:2*r,height:2*r))
    }
    func stroke(_ path: NSBezierPath, _ width: CGFloat, _ rgb: Int, _ opacity: CGFloat = 1) {
        color(rgb,opacity).setStroke()
        path.lineWidth = width
        path.stroke()
    }
    func shadow(_ blur: CGFloat, _ offset: CGFloat, _ opacity: CGFloat, _ draw: () -> Void) {
        NSGraphicsContext.saveGraphicsState()
        let s = NSShadow()
        s.shadowColor = color(0x001212,opacity)
        s.shadowOffset = NSSize(width:0,height:-offset*scale)
        s.shadowBlurRadius = blur*scale
        s.set()
        draw()
        NSGraphicsContext.restoreGraphicsState()
    }
    let tile = NSBezierPath(roundedRect:NSRect(x:100,y:100,width:824,height:824),xRadius:184,yRadius:184)
    shadow(26,16,0.38) {color(0x0b3835).setFill();tile.fill()}
    gradient(tile,[0x3e9983,0x136056,0x0a3736])
    stroke(tile,5,0xffffff,0.24)
    shadow(20,10,0.6) {color(0x061616).setFill();circle(351).fill()}
    gradient(circle(349),[0x263f40,0x08161b,0x0f2528])
    stroke(circle(349),7,0xffd07d)
    let c = ctx.cgContext
    c.saveGState()
    circle(337).addClip()
    c.translateBy(x:512,y:512)
    for i in 0..<360 {
        let a = Double(i)*Double.pi/180
        let strength = pow(abs(cos(a - 2.23)),12)
        c.setFillColor(color(0xa4cfbe,0.31*strength).cgColor)
        c.beginPath()
        c.move(to:.zero)
        c.addArc(center:.zero,radius:342,startAngle:a,endAngle:a+0.018,clockwise:false)
        c.fillPath()
    }
    c.restoreGState()
    if size >= 64 {
        for r in stride(from:200,through:330,by:size<128 ? 32:13) {
            stroke(circle(CGFloat(r)),3,0xd0ead9,0.20)
            stroke(circle(CGFloat(r-4)),3,0x020c12,0.4)
        }
    }
    gradient(circle(182),[0xffe2a0,0xfabc56,0xe48032])
    stroke(circle(181),6,0x080f14)
    stroke(circle(160),4,0xa45224,0.7)
    // An ivory quaver with a long, swept flag.
    let note = NSBezierPath()
    note.move(to:NSPoint(x:510,y:463))
    note.line(to:NSPoint(x:510,y:756))
    note.curve(to:NSPoint(x:682,y:519),controlPoint1:NSPoint(x:595,y:702),controlPoint2:NSPoint(x:760,y:675))
    note.curve(to:NSPoint(x:578,y:612),controlPoint1:NSPoint(x:681,y:574),controlPoint2:NSPoint(x:637,y:593))
    note.line(to:NSPoint(x:578,y:405))
    note.curve(to:NSPoint(x:351,y:329),controlPoint1:NSPoint(x:579,y:299),controlPoint2:NSPoint(x:406,y:268))
    note.curve(to:NSPoint(x:510,y:463),controlPoint1:NSPoint(x:293,y:392),controlPoint2:NSPoint(x:404,y:485))
    note.close()
    note.lineJoinStyle = .round
    shadow(9,7,0.52) { stroke(note, size <= 32 ? 44:28,0x122022) }
    gradient(note,[0xfffdf1,0xfff5d5])
    ctx.flushGraphics()
    return bitmap.representation(using:.png,properties:[:])!
}
for points in [16,32,128,256,512] {
    for factor in [1,2] {
        let name = "icon_\(points)x\(points)" + (factor == 1 ? "" : "@2x") + ".png"
        try draw(points*factor).write(to: URL(fileURLWithPath:CommandLine.arguments[1]).appendingPathComponent(name))
    }
}
