import { useCallback, useEffect, useImperativeHandle, useRef, useState, forwardRef } from 'react';
import { RotateCcw, Shield } from 'lucide-react';

const CAPTCHA_CHARS = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';

function generateChallenge(length = 6): string {
  const bytes = new Uint8Array(length);
  if (typeof window !== 'undefined' && window.crypto?.getRandomValues) {
    window.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < length; i++) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  let out = '';
  for (let i = 0; i < length; i++) {
    out += CAPTCHA_CHARS[bytes[i] % CAPTCHA_CHARS.length];
  }
  return out;
}

export interface CanvasCaptchaHandle {
  validate: () => boolean;
  reset: () => void;
}

interface CanvasCaptchaProps {
  isBright: boolean;
  onChange?: () => void;
}

const CanvasCaptcha = forwardRef<CanvasCaptchaHandle, CanvasCaptchaProps>(
  function CanvasCaptcha({ isBright, onChange }, ref) {
    const [code, setCode] = useState<string>(() => generateChallenge());
    const [value, setValue] = useState('');
    const canvasRef = useRef<HTMLCanvasElement>(null);

    const draw = useCallback(
      (challenge: string) => {
        const canvas = canvasRef.current;
        if (!canvas) return;
        const ctx = canvas.getContext('2d');
        if (!ctx) return;

        const w = canvas.width;
        const h = canvas.height;

        ctx.clearRect(0, 0, w, h);
        ctx.fillStyle = isBright ? '#fafafa' : '#09090b';
        ctx.fillRect(0, 0, w, h);

        // Subtle interference lines
        for (let i = 0; i < 6; i++) {
          ctx.strokeStyle = isBright
            ? `rgba(0, 0, 0, ${0.12 + (i % 3) * 0.05})`
            : `rgba(255, 255, 255, ${0.14 + (i % 3) * 0.05})`;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(Math.random() * 30, Math.random() * h);
          ctx.bezierCurveTo(
            w * 0.35,
            Math.random() * h,
            w * 0.65,
            Math.random() * h,
            w - Math.random() * 20,
            Math.random() * h
          );
          ctx.stroke();
        }

        // Noise dots
        for (let i = 0; i < 48; i++) {
          ctx.fillStyle = isBright
            ? 'rgba(0, 0, 0, 0.16)'
            : 'rgba(255, 255, 255, 0.18)';
          ctx.fillRect(Math.random() * w, Math.random() * h, 1.5, 1.5);
        }

        // Distorted characters
        const step = (w - 32) / challenge.length;
        for (let i = 0; i < challenge.length; i++) {
          const ch = challenge[i];
          const x = 20 + i * step + (Math.random() * 4 - 2);
          const y = h / 2 + (Math.random() * 6 - 3);
          const angle = (Math.random() - 0.5) * 0.42;

          ctx.save();
          ctx.translate(x, y);
          ctx.rotate(angle);
          ctx.font = `600 ${20 + Math.floor(Math.random() * 4)}px Inter, ui-monospace, sans-serif`;
          ctx.textBaseline = 'middle';
          ctx.fillStyle = isBright ? '#0a0a0a' : '#f4f4f5';
          ctx.fillText(ch, 0, 0);
          ctx.restore();
        }
      },
      [isBright]
    );

    useEffect(() => {
      draw(code);
    }, [code, draw]);

    const regenerate = useCallback(() => {
      const next = generateChallenge();
      setCode(next);
      setValue('');
    }, []);

    useImperativeHandle(
      ref,
      () => ({
        validate: () => {
          const ok = value.trim().toUpperCase() === code;
          if (!ok) {
            regenerate();
          }
          return ok;
        },
        reset: () => {
          regenerate();
        },
      }),
      [value, code, regenerate]
    );

    const borderCls = isBright ? 'border-black/15' : 'border-white/20';
    const inputCls = isBright
      ? 'border-black/15 bg-white text-black placeholder:text-neutral-400 focus:border-black/40'
      : 'border-white/20 bg-neutral-950 text-white placeholder:text-neutral-500 focus:border-white/50';
    const btnCls = isBright
      ? 'border-black/15 bg-white text-neutral-700 hover:bg-neutral-100 hover:text-black'
      : 'border-white/20 bg-neutral-950 text-neutral-200 hover:bg-neutral-900 hover:text-white';

    return (
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <label
            htmlFor="captcha-input"
            className="inline-flex items-center gap-1.5 text-xs font-medium opacity-80"
          >
            <Shield className="h-3.5 w-3.5" aria-hidden="true" />
            Human Verification
          </label>
          <span className="text-[11px] opacity-70">Case-insensitive</span>
        </div>

        <div className="flex items-center gap-2">
          <canvas
            ref={canvasRef}
            width={220}
            height={48}
            aria-label="CAPTCHA verification image"
            className={`h-12 flex-1 rounded-lg border select-none ${borderCls}`}
          />
          <button
            type="button"
            onClick={() => {
              regenerate();
              onChange?.();
            }}
            aria-label="Refresh CAPTCHA"
            title="New verification code"
            className={`flex h-12 w-12 shrink-0 cursor-pointer items-center justify-center rounded-lg border transition-colors ${btnCls}`}
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <input
          id="captcha-input"
          type="text"
          autoComplete="off"
          spellCheck={false}
          maxLength={6}
          value={value}
          onChange={(e) => {
            setValue(e.target.value.toUpperCase());
            onChange?.();
          }}
          placeholder="Enter 6-character code"
          className={`w-full rounded-lg border px-3.5 py-2 text-sm tracking-[0.18em] uppercase focus:outline-none ${inputCls}`}
        />
      </div>
    );
  }
);

export default CanvasCaptcha;
