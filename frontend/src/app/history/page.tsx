import Showcase from "@/components/Showcase";
export default function History() {
  return (
    <main className="wrap history">
      <h1>Audit history</h1>
      <p>Runs saved for this browser.</p>
      <Showcase history />
    </main>
  );
}
