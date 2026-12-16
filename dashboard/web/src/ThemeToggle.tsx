import { useState } from "react";
import { Icon } from "./Icon";

export function ThemeToggle() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);

  function switchTheme() {
    const other = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = other;
    localStorage.setItem("theme", other);
    setTheme(other);
  }

  return (
    <button
      type="button"
      role="switch"
      className="theme-toggle"
      aria-checked={theme === "dark"}
      aria-label="Dark theme"
      onClick={switchTheme}
    >
      <span data-active={theme !== "dark"}>
        <Icon name="sun" size={16} />
      </span>
      <span data-active={theme === "dark"}>
        <Icon name="moon" size={16} />
      </span>
    </button>
  );
}
