import "./globals.css";

export const metadata = {
  metadataBase: new URL("https://mindgenie-lime.vercel.app"),
  title: "MindGenie — মনের জিন",
  description:
    "Think of a famous person. The genie will guess who it is! / বিখ্যাত কোনো ব্যক্তির কথা ভাবো, জিন অনুমান করে বলবে কে!",
  openGraph: {
    title: "MindGenie — মনের জিন",
    description:
      "মনে মনে ভাবো, জিন অনুমান করে বলবে! ২,০০,০০০ বাস্তব ও কাল্পনিক চরিত্র নিয়ে বাংলা + English guessing game।",
    url: "https://mindgenie-lime.vercel.app",
    siteName: "MindGenie",
    locale: "bn_BD",
    type: "website",
    // Preview image comes from app/opengraph-image.js (code-rendered).
  },
  twitter: {
    card: "summary_large_image",
    title: "MindGenie — মনের জিন",
    description: "মনে মনে ভাবো, জিন অনুমান করে বলবে!",
    // Preview image comes from app/twitter-image.js.
  },
};

export default function RootLayout({ children }) {
  return (
    <html lang="bn">
      <body>{children}</body>
    </html>
  );
}
