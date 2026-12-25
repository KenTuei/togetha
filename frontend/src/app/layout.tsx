import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Togetha",
  description: "Make room for good plans.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
