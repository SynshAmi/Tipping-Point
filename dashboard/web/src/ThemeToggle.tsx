import { useState } from "react";

export function ThemeToggle() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const other = theme === "dark" ? "light" : "dark";

  function switchTheme() {
    document.documentElement.dataset.theme = other;
    localStorage.setItem("theme", other);
    setTheme(other);
  }

  return (
    <button type="button" className="theme-toggle" onClick={switchTheme}>
      {other === "dark" ? "Dark theme" : "Light theme"}
    </button>
  );
}
