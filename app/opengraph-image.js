import { ImageResponse } from "next/og";
import { LATIN_BOLD } from "./og-fonts";
import { TITLE_BN, TAGLINE_BN, COUNT_LINE } from "./og-text";

// Share preview image, rendered from code at build time (1200x630).
// This replaces the old static public/og.png binary so the whole
// project stays pushable as text. Twitter reuses it via
// app/twitter-image.js. The Latin font is an embedded subset
// (app/og-fonts.js), Bengali lines are pre-shaped SVG outlines
// (app/og-text.js — Satori cannot reorder Bengali vowel signs) and
// the genie is inline SVG, so rendering needs no network; fetching
// fonts/emoji during the build proved unreliable.
export const alt = "MindGenie — মনের জিন";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

const fontData = (b64) => {
  const buf = Buffer.from(b64, "base64");
  return buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
};

// Simplified flat-colour version of the genie from app/page.js.
function GenieSvg() {
  return (
    <svg width="380" height="380" viewBox="0 0 240 240">
      {/* smoke tail */}
      <path d="M86 196 C70 214 96 222 112 214 C126 207 118 196 132 202 C150 210 168 198 154 188 L140 172 L100 172 Z" fill="#8b5cf6" />
      {/* body */}
      <path d="M74 176 C74 138 92 124 120 124 C148 124 166 138 166 176 C166 190 150 196 120 196 C90 196 74 190 74 176Z" fill="#2dd4bf" />
      {/* vest */}
      <path d="M88 132 L120 168 L152 132 L158 176 C158 188 140 194 120 194 C100 194 82 188 82 176Z" fill="#5b21b6" />
      <path d="M88 132 L120 168 L152 132" stroke="#f5c542" strokeWidth="6" fill="none" strokeLinecap="round" />
      {/* arms */}
      <path d="M78 142 C52 150 40 132 46 114" stroke="#2dd4bf" strokeWidth="17" fill="none" strokeLinecap="round" />
      <path d="M162 142 C188 150 200 132 194 114" stroke="#2dd4bf" strokeWidth="17" fill="none" strokeLinecap="round" />
      <circle cx="46" cy="110" r="11" fill="#8be9d8" />
      <circle cx="194" cy="110" r="11" fill="#8be9d8" />
      <circle cx="58" cy="140" r="9" fill="none" stroke="#f5c542" strokeWidth="5" />
      <circle cx="182" cy="140" r="9" fill="none" stroke="#f5c542" strokeWidth="5" />
      {/* head */}
      <ellipse cx="120" cy="104" rx="52" ry="50" fill="#5eead4" />
      <path d="M68 104 L44 92 L62 122Z" fill="#2dd4bf" />
      <path d="M172 104 L196 92 L178 122Z" fill="#2dd4bf" />
      {/* beard */}
      <path d="M92 138 C100 162 112 170 120 182 C128 170 140 162 148 138 C138 150 102 150 92 138Z" fill="#134e4a" />
      <ellipse cx="82" cy="128" rx="10" ry="6" fill="#f9a8d4" />
      <ellipse cx="158" cy="128" rx="10" ry="6" fill="#f9a8d4" />
      {/* happy eyes + smile */}
      <path d="M78 108 q10 -12 20 0" stroke="#3b1470" strokeWidth="5" fill="none" strokeLinecap="round" />
      <path d="M142 108 q10 -12 20 0" stroke="#3b1470" strokeWidth="5" fill="none" strokeLinecap="round" />
      <path d="M76 90 q12 -8 24 -2" stroke="#134e4a" strokeWidth="5" fill="none" strokeLinecap="round" />
      <path d="M140 88 q12 -6 24 2" stroke="#134e4a" strokeWidth="5" fill="none" strokeLinecap="round" />
      <path d="M96 140 q24 22 48 0" stroke="#3b1470" strokeWidth="5" fill="none" strokeLinecap="round" />
      {/* turban */}
      <path d="M64 74 C64 34 92 20 120 20 C148 20 176 34 176 74 C176 86 150 92 120 92 C90 92 64 86 64 74Z" fill="#7c3aed" />
      <path d="M64 74 C90 60 150 60 176 74 C176 86 150 92 120 92 C90 92 64 86 64 74Z" fill="#5b21b6" />
      <path d="M84 34 C104 24 136 24 156 34" stroke="#a78bfa" strokeWidth="6" fill="none" strokeLinecap="round" />
      <circle cx="120" cy="66" r="13" fill="#f5c542" />
      <path d="M120 56 L128 66 L120 78 L112 66Z" fill="#e11d48" />
      <path d="M150 30 C168 6 190 4 198 10 C190 26 172 36 154 40Z" fill="#2dd4bf" />
      {/* lamp */}
      <g transform="translate(88 206)">
        <ellipse cx="32" cy="16" rx="34" ry="10" fill="#f5c542" />
        <path d="M62 12 L84 4 L66 20Z" fill="#f0a832" />
        <path d="M2 12 C-10 6 -12 -4 -4 -8" stroke="#f0a832" strokeWidth="5" fill="none" strokeLinecap="round" />
        <rect x="24" y="2" width="16" height="7" rx="3" fill="#b45309" />
      </g>
      {/* sparkles */}
      <path d="M36 52 l3 8 8 3 -8 3 -3 8 -3 -8 -8 -3 8 -3Z" fill="#f5c542" />
      <path d="M204 70 l2.5 7 7 2.5 -7 2.5 -2.5 7 -2.5 -7 -7 -2.5 7 -2.5Z" fill="#ffe29a" />
      <path d="M196 160 l2 6 6 2 -6 2 -2 6 -2 -6 -6 -2 6 -2Z" fill="#f5c542" />
    </svg>
  );
}

// One pre-shaped text line (see app/og-text.js).
function ShapedLine({ line, color, marginTop }) {
  return (
    <div style={{ display: "flex", marginTop }}>
      <svg width={line.width} height={line.height} viewBox={`0 0 ${line.width} ${line.height}`}>
        {line.paths.map(([transform, d], i) => (
          <path key={i} transform={transform} d={d} fill={color} />
        ))}
      </svg>
    </div>
  );
}

export default function OpenGraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          alignItems: "center",
          background:
            "linear-gradient(135deg, #2e1065 0%, #1e0a4a 55%, #12042e 100%)",
          fontFamily: "'Liberation Sans', sans-serif",
          padding: "0 60px",
          position: "relative",
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            width: 420,
            height: 420,
            borderRadius: 210,
            background:
              "radial-gradient(circle at 50% 40%, rgba(167,139,250,0.40), rgba(124,58,237,0.06) 70%)",
          }}
        >
          <GenieSvg />
        </div>
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            marginLeft: 44,
          }}
        >
          <div style={{ display: "flex", fontSize: 100, fontWeight: 700 }}>
            <span style={{ color: "#ffffff" }}>Mind</span>
            <span style={{ color: "#f5c542" }}>Genie</span>
          </div>
          <ShapedLine line={TITLE_BN} color="#c4b5fd" marginTop={2} />
          <ShapedLine line={TAGLINE_BN} color="#ede9fe" marginTop={30} />
          <ShapedLine line={COUNT_LINE} color="#a78bfa" marginTop={16} />
        </div>
        {/* sparkle dots */}
        <div style={{ position: "absolute", top: 52, left: 96, width: 12, height: 12, borderRadius: 6, background: "#f5c542" }} />
        <div style={{ position: "absolute", top: 78, right: 120, width: 9, height: 9, borderRadius: 5, background: "#ffe29a" }} />
        <div style={{ position: "absolute", bottom: 60, left: 170, width: 8, height: 8, borderRadius: 4, background: "#a78bfa" }} />
        <div style={{ position: "absolute", bottom: 88, right: 76, width: 11, height: 11, borderRadius: 6, background: "#f5c542" }} />
      </div>
    ),
    {
      ...size,
      fonts: [
        { name: "Liberation Sans", data: fontData(LATIN_BOLD), weight: 700, style: "normal" },
      ],
    }
  );
}
