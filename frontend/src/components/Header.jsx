import { Sun, Moon, Film } from "lucide-react";
import { useTheme } from "./ThemeProvider.jsx";

export default function Header() {
  const { theme, toggle } = useTheme();

  return (
    <header className="flex items-center justify-between px-6 py-5 sm:px-10">
      <div className="flex items-center gap-2.5">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-ink dark:bg-paper">
          <Film className="h-4 w-4 text-paper dark:text-ink" strokeWidth={2} />
        </div>
        <span className="font-display text-lg font-semibold tracking-tight">
          Reel
        </span>
      </div>

      <button
        onClick={toggle}
        aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
        className="flex h-9 w-9 items-center justify-center rounded-lg border border-line-light text-muted-light transition-colors hover:bg-ink/5 dark:border-line dark:text-muted dark:hover:bg-paper/5"
      >
        {theme === "dark" ? (
          <Sun className="h-4 w-4" strokeWidth={2} />
        ) : (
          <Moon className="h-4 w-4" strokeWidth={2} />
        )}
      </button>
    </header>
  );
}