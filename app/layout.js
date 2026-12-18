import "./globals.css";

export const metadata = {
  title: "MindGenie — মনের জিন",
  description:
    "Think of a famous person. The genie will guess who it is! / বিখ্যাত কোনো ব্যক্তির কথা ভাবো, জিন অনুমান করে বলবে কে!",
};

export default function RootLayout({ children }) {
  return (
    <html lang="bn">
      <body>{children}</body>
    </html>
  );
}
