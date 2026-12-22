import "./globals.css";
import GoogleOAuthWrapper from "../components/GoogleOAuthWrapper";

export const metadata = { 
  title: "Abrazy.ai - Your AI Command Center", 
  description: "Chat with specialist AI agents, connect your apps and automate daily work. Built in Pakistan." 
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased">
        <GoogleOAuthWrapper>{children}</GoogleOAuthWrapper>
      </body>
    </html>
  );
}
