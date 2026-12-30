/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        obsidian: '#0A0A09',
        slatefilm: '#121210',
        slatehover: '#181715',
        ivory: '#F4F1EA',
        editorial: '#8C887E',
        telemetry: '#56534C',
        vermilion: '#D9381E',
      },
      fontFamily: {
        serif: ['"Instrument Serif"', '"Noto Serif SC"', 'Georgia', 'serif'],
        sans: ['"Plus Jakarta Sans"', '"Noto Sans SC"', '-apple-system', 'BlinkMacSystemFont', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
    },
  },
  plugins: [],
};
