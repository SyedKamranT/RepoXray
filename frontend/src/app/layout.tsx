import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "@xyflow/react/dist/style.css";
import "./globals.css";
import Header from "@/components/Header";
export const metadata = {
  title: "RepoXray — Repository audits",
  description:
    "Whole-repository consensus code review, with line-verified evidence.",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Header />
        {children}
      </body>
    </html>
  );
}
