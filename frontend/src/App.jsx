import React from "react";
import { createRoot } from "react-dom/client";
import Dashboard from "./Dashboard.jsx";

function App() {
  return <Dashboard />;
}

const rootEl =
  document.getElementById("root") ||
  (() => {
    const el = document.createElement("div");
    el.id = "root";
    document.body.appendChild(el);
    return el;
  })();

createRoot(rootEl).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);

export default App;