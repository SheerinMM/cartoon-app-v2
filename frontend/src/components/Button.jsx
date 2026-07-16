import { Loader2 } from "lucide-react";
import { cn } from "../lib/utils.js";

const variants = {
  primary:
    "bg-gold text-ink hover:bg-gold-hover active:scale-[0.98] shadow-sm disabled:bg-gold/40",
  ghost:
    "bg-transparent text-ink dark:text-paper border border-line-light dark:border-line hover:bg-ink/5 dark:hover:bg-paper/5 active:scale-[0.98] disabled:opacity-40",
  danger:
    "bg-danger text-white hover:bg-danger/90 active:scale-[0.98] disabled:bg-danger/40",
};

export default function Button({
  children,
  variant = "primary",
  loading = false,
  disabled = false,
  className,
  icon: Icon,
  as: Tag = "button",
  ...props
}) {
  const isButtonTag = Tag === "button";
  return (
    <Tag
      {...(isButtonTag ? { disabled: disabled || loading } : {})}
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-lg px-5 py-2.5",
        "font-body text-sm font-medium transition-all duration-150",
        "disabled:cursor-not-allowed",
        (disabled || loading) && !isButtonTag && "pointer-events-none opacity-40",
        variants[variant],
        className
      )}
      {...props}
    >
      {loading ? (
        <Loader2 className="h-4 w-4 animate-spin" strokeWidth={2} />
      ) : (
        Icon && <Icon className="h-4 w-4" strokeWidth={2} />
      )}
      {children}
    </Tag>
  );
}