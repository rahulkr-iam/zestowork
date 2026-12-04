import { useEffect, useState } from "react";

// Replace this with your app. It only proves the frontend can reach the backend.
export default function App() {
  const [health, setHealth] = useState(null);
  useEffect(() => {
    fetch("/api/health").then((r) => r.json()).then(setHealth).catch((e) => setHealth({ error: String(e) }));
  }, []);
  return (
    <main style={{ fontFamily: "system-ui", padding: 24 }}>
      <h1>Review Insights</h1>
      <pre>{health ? JSON.stringify(health, null, 2) : "checking backend..."}</pre>
    </main>
  );
}
