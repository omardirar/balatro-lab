import React from "react";
import { createRoot } from "react-dom/client";
import Shell from "./Shell";
createRoot(document.getElementById("root")).render(<Shell />);
if ("serviceWorker" in navigator && isSecureContext)
  navigator.serviceWorker.register("/lab/sw.js").catch(console.error);
