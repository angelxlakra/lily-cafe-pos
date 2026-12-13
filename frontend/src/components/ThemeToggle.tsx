import { Moon, Sun } from '@phosphor-icons/react';
import { useTheme } from '../contexts/ThemeContext';

export function ThemeToggle() {
  const { theme, toggleTheme } = useTheme();
  const isDark = theme === 'dark';

  return (
    <button
      onClick={toggleTheme}
      className={`
        relative flex items-center justify-center w-12 h-12 rounded-full 
        transition-all duration-300 hover:scale-110 active:scale-95
        border-2 border-neutral-border
        bg-gradient-soft dark:bg-none dark:bg-[#3A3128]
        shadow-medium dark:shadow-strong
      `}
      aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
    >
      {/* Icon Container with rotation animation */}
      <div
        className={`flex items-center justify-center transition-transform duration-500 motion-reduce:transition-none ${
          isDark ? 'rotate-180' : 'rotate-0'
        }`}
      >
        {isDark ? (
          <Moon
            size={24}
            weight="fill"
            className="text-coffee-brown drop-shadow-md"
          />
        ) : (
          <Sun
            size={24}
            weight="fill"
            className="text-coffee-brown drop-shadow-md"
          />
        )}
      </div>
    </button>
  );
}
