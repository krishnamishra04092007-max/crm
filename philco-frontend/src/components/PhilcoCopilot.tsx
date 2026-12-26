import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import {
  ArrowRight,
  ArrowUp,
  Check,
  ChevronDown,
  Lock,
  Mic,
  MicOff,
  RotateCcw,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Square,
  TriangleAlert,
  Volume2,
  X,
} from 'lucide-react';
import {
  ParticleAgent,
  type ParticleAgentState,
} from '@/components/ui/particle-agent';
import {
  ROLE_META,
  TASK_STATUS_LABEL,
  getVisibleTasks,
  mapResourceToView,
  type CopilotResponse,
  type TaskItem,
  type UserRole,
} from '@/data/philcoTypes';
import { IS_API_MODE, philcoApi } from '@/services';

interface SpeechRecognitionResultAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechRecognitionResultAlternativeLike;
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: {
    length: number;
    [index: number]: SpeechRecognitionResultLike;
  };
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionInstance {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: SpeechRecognitionEventLike) => void) | null;
  onerror: ((e: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionInstance;

const VOICE_SETTINGS_KEY = 'philco-voice-settings-v1';

interface VoiceSettings {
  voiceUri: string;
  rate: number;
  pitch: number;
  preset: 'friendly' | 'calm' | 'fast' | 'custom';
  chimes: boolean;
}

const VOICE_PRESETS: Record<'friendly' | 'calm' | 'fast', { label: string; rate: number; pitch: number }> = {
  friendly: { label: 'Friendly', rate: 0.96, pitch: 1.04 },
  calm: { label: 'Calm', rate: 0.88, pitch: 0.97 },
  fast: { label: 'Fast', rate: 1.12, pitch: 1.0 },
};

const DEFAULT_VOICE_SETTINGS: VoiceSettings = {
  voiceUri: '',
  rate: VOICE_PRESETS.friendly.rate,
  pitch: VOICE_PRESETS.friendly.pitch,
  preset: 'friendly',
  chimes: true,
};

function readVoiceSettings(): VoiceSettings {
  if (typeof window === 'undefined') return DEFAULT_VOICE_SETTINGS;
  try {
    const raw = window.localStorage.getItem(VOICE_SETTINGS_KEY);
    if (!raw) return DEFAULT_VOICE_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<VoiceSettings>;
    return {
      voiceUri: typeof parsed.voiceUri === 'string' ? parsed.voiceUri : '',
      rate: typeof parsed.rate === 'number' ? Math.min(1.3, Math.max(0.75, parsed.rate)) : DEFAULT_VOICE_SETTINGS.rate,
      pitch: typeof parsed.pitch === 'number' ? Math.min(1.25, Math.max(0.8, parsed.pitch)) : DEFAULT_VOICE_SETTINGS.pitch,
      preset: parsed.preset === 'calm' || parsed.preset === 'fast' || parsed.preset === 'custom' ? parsed.preset : 'friendly',
      chimes: parsed.chimes !== false,
    };
  } catch {
    return DEFAULT_VOICE_SETTINGS;
  }
}

function playPhilcoChime(kind: 'listen' | 'reply') {
  if (typeof window === 'undefined') return;
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    if (ctx.state === 'suspended') {
      void ctx.resume().catch(() => {});
    }
    const now = ctx.currentTime;
    const notes = kind === 'listen' ? [440, 554.37] : [523.25, 659.25];
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(freq, now + idx * 0.085);
      gain.gain.setValueAtTime(0.0001, now + idx * 0.085);
      gain.gain.exponentialRampToValueAtTime(0.04, now + idx * 0.085 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.085 + 0.2);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * 0.085);
      osc.stop(now + idx * 0.085 + 0.22);
    });
    window.setTimeout(() => {
      void ctx.close().catch(() => {});
    }, 480);
  } catch {
    /* ignore audio context restrictions */
  }
}

const NOVELTY_VOICE_RE =
  /compact|zarvox|fred|albert|bad news|bahh|bells|boing|bubbles|cellos|deranged|good news|hysterical|jester|organ|pipe|ralph|superstar|trinoids|whisper|wobble|junior|kathy|princess|agnes|bruce|boomer|eddy|flo|grandma|grandpa|reed|rocko|sandy|shelley/i;
const FRIENDLY_VOICE_SCORE = (v: SpeechSynthesisVoice): number => {
  let score = 0;
  const name = v.name.toLowerCase();
  const lang = v.lang.toLowerCase();
  if (lang.startsWith('en-us')) score += 30;
  else if (lang.startsWith('en-gb')) score += 22;
  else if (lang.startsWith('en-au')) score += 12;
  else if (lang.startsWith('en')) score += 5;
  if (/natural|neural|premium|enhanced/i.test(name)) score += 35;
  if (/ava|zoe|samantha|allison|google us english|google uk english female|aria|jenny|daniel|serena|alex/i.test(name)) score += 30;
  if (/siri|google/i.test(name)) score += 18;
  if (v.localService) score += 2;
  return score;
};

function getFriendlyEnglishVoices(): SpeechSynthesisVoice[] {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) return [];
  const raw = window.speechSynthesis.getVoices();
  const english = raw.filter(
    (v) => v.lang.toLowerCase().startsWith('en') && !NOVELTY_VOICE_RE.test(v.name)
  );
  const pool = english.length > 0 ? english : raw.filter((v) => !NOVELTY_VOICE_RE.test(v.name));
  return pool.slice().sort((a, b) => FRIENDLY_VOICE_SCORE(b) - FRIENDLY_VOICE_SCORE(a));
}

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

interface ChatMessage {
  id: string;
  sender: 'user' | 'philco';
  text?: string;
  response?: CopilotResponse;
}

interface PhilcoCopilotProps {
  docked?: boolean;
  open: boolean;
  onClose: () => void;
  role: UserRole;
  userName?: string;
  userEmail?: string;
  userTeam?: string;
  isBright: boolean;
  liveTasks?: TaskItem[];
  onAdvanceTask?: (taskId: string) => void;
  onOpenTask?: (taskId: string) => void;
  onNavigate?: (view: string) => void;
  onFlagBlocker?: (taskId: string) => void;
  initialQuery?: { text: string; id: number } | null;
  focusTick?: number;
}

function buildWelcome(role: UserRole, userName?: string, userTeam?: string): ChatMessage {
  const meta = ROLE_META[role];
  const firstName = userName?.trim().split(/\s+/)[0];
  const teamLabel = userTeam || (role === 'intern' ? 'Task Team 1' : role === 'hr' ? 'HR Operations' : 'Management');
  return {
    id: `welcome-${role}-${firstName || 'user'}`,
    sender: 'philco',
    response: {
      title: firstName ? `Welcome, ${firstName}` : `Philco · ${meta.label}`,
      badge: `${meta.clearanceLabel} · ${teamLabel}`,
      body:
        role === 'intern' && firstName
          ? `Your ${teamLabel} workspace is ready. Start with T-101 (Workstation Setup), T-102 (NDA-2026), or select any assignment above for complete instructions and templates.`
          : meta.scopeSummary,
      meta: 'Live task statuses and clickable references synced with your workspace.',
    },
  };
}

export default function PhilcoCopilot({
  docked = false,
  open,
  onClose,
  role,
  userName,
  userEmail,
  userTeam,
  isBright,
  liveTasks,
  onAdvanceTask,
  onOpenTask,
  onNavigate,
  onFlagBlocker,
  initialQuery,
  focusTick = 0,
}: PhilcoCopilotProps) {
  const [messages, setMessages] = useState<ChatMessage[]>(() => [
    buildWelcome(role, userName, userTeam),
  ]);
  const [input, setInput] = useState('');
  const [taskFilter, setTaskFilter] = useState('');
  const [taskMenuOpen, setTaskMenuOpen] = useState(false);
  const [flaggedIds, setFlaggedIds] = useState<Record<string, boolean>>({});
  const [inputFocused, setInputFocused] = useState(false);
  const [busyState, setBusyState] = useState<ParticleAgentState | null>(null);
  const [voiceActive, setVoiceActive] = useState(false);
  const [voiceLevel, setVoiceLevel] = useState<number | undefined>(undefined);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [speakingMsgId, setSpeakingMsgId] = useState<string | null>(null);
  const [voiceMenuOpen, setVoiceMenuOpen] = useState(false);
  const [availableVoices, setAvailableVoices] = useState<SpeechSynthesisVoice[]>(() => getFriendlyEnglishVoices());
  const [voiceSettings, setVoiceSettings] = useState<VoiceSettings>(() => readVoiceSettings());
  const updateVoiceSettings = (patch: Partial<VoiceSettings>) => {
    setVoiceSettings((prev) => {
      const next = { ...prev, ...patch };
      try {
        window.localStorage.setItem(VOICE_SETTINGS_KEY, JSON.stringify(next));
      } catch {
        /* ignore storage errors */
      }
      return next;
    });
  };
  const busyTimersRef = useRef<number[]>([]);
  const recognitionRef = useRef<SpeechRecognitionInstance | null>(null);
  const audioStreamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const levelRafRef = useRef<number | null>(null);
  const baseInputRef = useRef<string>('');
  const latestTranscriptRef = useRef<string>('');
  const voiceTurnCancelledRef = useRef(false);
  const voiceSessionRef = useRef(0);
  const speakSeqRef = useRef(0);
  const feedRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const lastQueryId = useRef<number | null>(null);

  const clearBusyTimers = () => {
    busyTimersRef.current.forEach((id) => window.clearTimeout(id));
    busyTimersRef.current = [];
  };

  const stopAudioMeter = () => {
    if (levelRafRef.current !== null) {
      cancelAnimationFrame(levelRafRef.current);
      levelRafRef.current = null;
    }
    if (audioStreamRef.current) {
      audioStreamRef.current.getTracks().forEach((t) => t.stop());
      audioStreamRef.current = null;
    }
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    setVoiceLevel(undefined);
  };

  const stopVoiceInput = (cancelAutoSend = true) => {
    if (cancelAutoSend) {
      voiceTurnCancelledRef.current = true;
      voiceSessionRef.current += 1;
    }
    const rec = recognitionRef.current;
    recognitionRef.current = null;
    if (rec) {
      try {
        if (cancelAutoSend) rec.abort();
        else rec.stop();
      } catch {
        /* ignore stop errors */
      }
    }
    stopAudioMeter();
    setVoiceActive(false);
  };

  const stopSpeaking = () => {
    speakSeqRef.current += 1;
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        /* ignore synthesis cancel errors */
      }
    }
    setSpeakingMsgId(null);
  };

  const buildSpokenReply = (res: CopilotResponse): string => {
    if (res.spoken) return res.spoken;
    const clean = (s: string) =>
      s
        .replace(/[`*#]/g, '')
        .replace(/\bT-(\d+)/g, 'Task T $1')
        .replace(/\bHR-(\d+)/g, 'HR task $1')
        .replace(/·/g, ',')
        .replace(/\s+/g, ' ')
        .trim();
    const parts: string[] = [clean(res.body)];
    if (res.bullets && res.bullets.length > 0 && !res.restricted) {
      const topSteps = res.bullets.slice(0, 2).map((b, i) => `Step ${i + 1}: ${clean(b)}`);
      parts.push(topSteps.join('. '));
    }
    return parts.join('. ');
  };

  const speakText = (msgId: string, textToRead: string) => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    const seq = ++speakSeqRef.current;
    try {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(textToRead);
      const voices = getFriendlyEnglishVoices();
      const preferred =
        (voiceSettings.voiceUri ? voices.find((v) => v.voiceURI === voiceSettings.voiceUri) : undefined) ??
        voices[0];
      if (preferred) utterance.voice = preferred;
      utterance.rate = voiceSettings.rate;
      utterance.pitch = voiceSettings.pitch;
      utterance.onend = () => {
        if (speakSeqRef.current !== seq) return;
        setSpeakingMsgId(null);
      };
      utterance.onerror = () => {
        if (speakSeqRef.current !== seq) return;
        setSpeakingMsgId(null);
      };
      setSpeakingMsgId(msgId);
      window.speechSynthesis.speak(utterance);
    } catch {
      if (speakSeqRef.current === seq) setSpeakingMsgId(null);
    }
  };

  const attachAudioMeter = async (stream: MediaStream) => {
    try {
      audioStreamRef.current = stream;
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      if (ctx.state === 'suspended') {
        await ctx.resume().catch(() => {});
      }
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i++) {
          const v = (data[i] - 128) / 128;
          sum += v * v;
        }
        const rms = Math.sqrt(sum / data.length);
        setVoiceLevel(Math.min(1, rms * 6));
        levelRafRef.current = requestAnimationFrame(tick);
      };
      levelRafRef.current = requestAnimationFrame(tick);
    } catch {
      setVoiceLevel(undefined);
    }
  };

  const toggleVoiceInput = async () => {
    if (voiceActive) {
      // Stopping manually submits what was captured so far
      stopVoiceInput(false);
      return;
    }
    stopSpeaking();
    setVoiceNotice(null);
    voiceTurnCancelledRef.current = false;
    latestTranscriptRef.current = '';

    // 1. Explicitly request real microphone permission FIRST so the browser prompt fires immediately
    let stream: MediaStream | null = null;
    if (navigator.mediaDevices?.getUserMedia) {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (err) {
        const name = err instanceof DOMException ? err.name : '';
        if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
          setVoiceNotice('Microphone permission was denied. Allow mic access in your browser settings for localhost and click the mic again.');
        } else if (name === 'NotFoundError') {
          setVoiceNotice('No microphone detected on this device.');
        } else {
          setVoiceNotice('Could not open microphone. Check macOS / browser mic permissions.');
        }
        return;
      }
    }

    // 2. Verify Speech-to-Text support in this browser
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      if (stream) stream.getTracks().forEach((t) => t.stop());
      setVoiceNotice('Microphone worked, but this browser does not support built-in Speech-to-Text. Open http://localhost:5174 in Google Chrome, Edge, or Safari to speak.');
      return;
    }

    // 3. Start live mic meter + speech recognition
    if (stream) {
      await attachAudioMeter(stream);
    }

    try {
      const sessionId = ++voiceSessionRef.current;
      let turnHandled = false;
      const rec = new Ctor();
      rec.lang = navigator.language?.toLowerCase().startsWith('en') ? navigator.language : 'en-IN';
      rec.continuous = false;
      rec.interimResults = true;
      baseInputRef.current = input.trim();

      rec.onresult = (event) => {
        if (voiceSessionRef.current !== sessionId) return;
        let finalText = '';
        let interimText = '';
        for (let i = 0; i < event.results.length; i++) {
          const result = event.results[i];
          const text = result[0]?.transcript ?? '';
          if (result.isFinal) finalText += text;
          else interimText += text;
        }
        const spokenOnly = [finalText.trim(), interimText.trim()].filter(Boolean).join(' ');
        latestTranscriptRef.current = spokenOnly;
        const combined = [baseInputRef.current, spokenOnly].filter(Boolean).join(' ');
        setInput(combined);
      };

      rec.onerror = (event) => {
        if (voiceSessionRef.current !== sessionId) return;
        turnHandled = true;
        const code = event.error;
        if (code === 'not-allowed' || code === 'service-not-allowed') {
          setVoiceNotice('Speech service blocked in this browser. Open Philco in Google Chrome or enable Dictation in Safari settings.');
        } else if (code === 'network') {
          setVoiceNotice('Speech-to-text network error. Check internet connection or use Chrome/Safari.');
        } else if (code === 'language-not-supported') {
          setVoiceNotice('Selected speech language is not supported by this browser.');
        } else if (code === 'audio-capture') {
          setVoiceNotice('No microphone input detected. Check your selected mic in System Settings.');
        } else if (code === 'no-speech') {
          setVoiceNotice('No speech heard. Click the mic and speak closer to your microphone.');
        } else if (code !== 'aborted') {
          setVoiceNotice(`Voice input error (${code}). You can type below instead.`);
        }
        voiceTurnCancelledRef.current = true;
        stopAudioMeter();
        setVoiceActive(false);
        recognitionRef.current = null;
      };

      rec.onend = () => {
        if (voiceSessionRef.current !== sessionId || turnHandled) return;
        turnHandled = true;
        recognitionRef.current = null;
        stopAudioMeter();
        setVoiceActive(false);
        const captured = latestTranscriptRef.current.trim();
        const combined = [baseInputRef.current, captured].filter(Boolean).join(' ').trim();
        latestTranscriptRef.current = '';
        baseInputRef.current = '';
        if (!voiceTurnCancelledRef.current && captured && combined) {
          ask(combined, true);
        } else {
          inputRef.current?.focus();
        }
      };

      recognitionRef.current = rec;
      setVoiceActive(true);
      if (voiceSettings.chimes) playPhilcoChime('listen');
      rec.start();
    } catch {
      stopVoiceInput(true);
      setVoiceNotice('Could not start speech recognition. Try reloading in Google Chrome or Safari.');
    }
  };

  const toggleReadAloud = (msgId: string, textToRead: string) => {
    if (speakingMsgId === msgId) {
      stopSpeaking();
      return;
    }
    stopVoiceInput(true);
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      setVoiceNotice('Read aloud is not supported in this browser.');
      return;
    }
    speakText(msgId, textToRead);
  };

  const triggerAgentPulse = () => {
    clearBusyTimers();
    setBusyState('thinking');
    const t1 = window.setTimeout(() => setBusyState('research'), 550);
    const t2 = window.setTimeout(() => setBusyState('speaking'), 1100);
    const t3 = window.setTimeout(() => setBusyState(null), 2400);
    busyTimersRef.current = [t1, t2, t3];
  };

  useEffect(() => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    const syncVoices = () => setAvailableVoices(getFriendlyEnglishVoices());
    syncVoices();
    window.speechSynthesis.addEventListener('voiceschanged', syncVoices);
    return () => window.speechSynthesis.removeEventListener('voiceschanged', syncVoices);
  }, []);

  useEffect(() => () => {
    clearBusyTimers();
    stopVoiceInput();
    stopSpeaking();
  }, []);

  const taskSource = liveTasks ?? [];
  const meta = ROLE_META[role];
  const visibleTasks = useMemo(
    () => (IS_API_MODE ? taskSource : getVisibleTasks(role, taskSource)),
    [role, taskSource]
  );
  const filteredTasks = useMemo(() => {
    const q = taskFilter.trim().toLowerCase();
    if (!q) return visibleTasks;
    return visibleTasks.filter(
      (t) =>
        t.id.toLowerCase().includes(q) ||
        t.title.toLowerCase().includes(q) ||
        (t.matter ?? t.matterId ?? '').toLowerCase().includes(q)
    );
  }, [visibleTasks, taskFilter]);

  const recordAudit = (trimmed: string, res: CopilotResponse) => {
    if (IS_API_MODE) return;
    void philcoApi.logInteraction({
      userName: userName || meta.label,
      userEmail: userEmail || `${role}@philco.co`,
      role,
      query: trimmed,
      responseTitle: res.title,
      responseSummary: res.body.slice(0, 180),
      restricted: Boolean(res.restricted),
      taskId: res.taskId,
    }).catch(() => {});
  };

  useEffect(() => {
    setMessages([buildWelcome(role, userName, userTeam)]);
    setInput('');
    setTaskFilter('');
    setTaskMenuOpen(false);
    setVoiceNotice(null);
    clearBusyTimers();
    stopVoiceInput();
    stopSpeaking();
    setBusyState(null);
  }, [role, userName, userTeam]);

  useEffect(() => {
    if (initialQuery && initialQuery.id !== lastQueryId.current) {
      lastQueryId.current = initialQuery.id;
      const trimmed = initialQuery.text.trim();
      if (trimmed) {
        triggerAgentPulse();
        setMessages((prev) => [
          ...prev,
          { id: `u-${initialQuery.id}`, sender: 'user', text: trimmed },
        ]);
        void philcoApi
          .askCopilot({ query: trimmed, role, liveTasks: taskSource, userName })
          .then((res) => {
            recordAudit(trimmed, res);
            setMessages((prev) => [
              ...prev,
              { id: `p-${initialQuery.id}`, sender: 'philco', response: res },
            ]);
          })
          .catch((err) => {
            const fallback: CopilotResponse = {
              title: 'Unable to Reach Philco',
              badge: 'Connection Error',
              restricted: true,
              body:
                err instanceof Error
                  ? err.message
                  : 'Philco could not complete this request. Please try again.',
            };
            setMessages((prev) => [
              ...prev,
              { id: `p-${initialQuery.id}`, sender: 'philco', response: fallback },
            ]);
          });
      }
    }
  }, [initialQuery, role]);

  useEffect(() => {
    if (open || focusTick > 0) {
      const t = window.setTimeout(() => inputRef.current?.focus(), 60);
      return () => window.clearTimeout(t);
    }
  }, [open, focusTick]);

  useEffect(() => {
    if (feedRef.current) {
      feedRef.current.scrollTop = feedRef.current.scrollHeight;
    }
  }, [messages, open, docked]);

  useEffect(() => {
    if (!docked && !open) {
      stopVoiceInput();
      stopSpeaking();
    }
  }, [docked, open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  const ask = (queryText: string, speakResponse = false) => {
    const trimmed = queryText.trim();
    if (!trimmed) return;
    stopVoiceInput(true);
    stopSpeaking();
    setVoiceNotice(null);
    triggerAgentPulse();
    const replyId = `p-${Date.now()}-${Math.random()}`;
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}-${Math.random()}`,
      sender: 'user',
      text: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    void philcoApi
      .askCopilot({ query: trimmed, role, liveTasks: taskSource, userName })
      .then((res) => {
        recordAudit(trimmed, res);
        setMessages((prev) => [...prev, { id: replyId, sender: 'philco', response: res }]);
        if (speakResponse) {
          if (voiceSettings.chimes) playPhilcoChime('reply');
          speakText(replyId, buildSpokenReply(res));
        } else {
          if (voiceSettings.chimes) playPhilcoChime('reply');
          inputRef.current?.focus();
        }
      })
      .catch((err) => {
        const fallback: CopilotResponse = {
          title: 'Unable to Reach Philco',
          badge: 'Connection Error',
          restricted: true,
          body:
            err instanceof Error
              ? err.message
              : 'Philco could not complete this request. Please try again.',
        };
        setMessages((prev) => [...prev, { id: replyId, sender: 'philco', response: fallback }]);
      });
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    ask(input);
  };

  const panelSurface = isBright
    ? 'bg-white text-black border-black/10'
    : 'bg-black text-white border-white/10';
  const subSurface = isBright
    ? 'bg-neutral-50 border-black/10'
    : 'bg-neutral-950 border-white/10';
  const hairline = isBright ? 'border-black/10' : 'border-white/10';
  const muted = isBright ? 'text-neutral-600' : 'text-neutral-300';
  const faint = isBright ? 'text-neutral-500' : 'text-neutral-400';
  const chipCls = isBright
    ? 'border-black/15 bg-white text-black hover:bg-neutral-100'
    : 'border-white/15 bg-black text-white hover:bg-white/10';
  const userBubble = isBright ? 'bg-black text-white' : 'bg-white text-black';
  const sendBtn = isBright
    ? 'bg-black text-white hover:bg-neutral-800 disabled:opacity-30'
    : 'bg-white text-black hover:bg-neutral-200 disabled:opacity-30';
  const inputCls = isBright
    ? 'border-black/15 bg-white text-black placeholder:text-neutral-400 focus:border-black/40'
    : 'border-white/20 bg-neutral-950 text-white placeholder:text-neutral-500 focus:border-white/50';

  const activeAgentState: ParticleAgentState = voiceActive
    ? 'voice'
    : speakingMsgId
      ? 'speaking'
      : busyState ?? (inputFocused || input.trim().length > 0 ? 'listening' : 'idle');

  const agentStateLabel: Record<ParticleAgentState, string> = {
    idle: 'Ready',
    listening: 'Typing',
    thinking: 'Thinking',
    research: 'Researching',
    review: 'Reviewing',
    analyse: 'Analysing',
    voice: 'Listening (Mic)',
    reading: 'Reading',
    speaking: 'Speaking',
    streaming: 'Streaming',
    error: 'Alert',
    asleep: 'Standby',
  };

  const panelInner = (
    <aside
      aria-label="Philco Copilot"
      className={
        docked && !open
          ? `flex h-full w-full min-w-0 flex-col overflow-hidden border-l ${panelSurface}`
          : `relative z-10 flex h-full w-full min-w-0 max-w-[440px] flex-col overflow-hidden border-l shadow-2xl ${panelSurface}`
      }
    >
      {/* Header */}
      <header className={`flex items-start justify-between gap-3 border-b px-4 py-3.5 ${hairline}`}>
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h2 className="text-xl font-bold leading-none tracking-tight">Philco</h2>
            <span
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10.5px] font-medium ${
                isBright ? 'border-black/15 text-neutral-700' : 'border-white/15 text-neutral-300'
              }`}
            >
              <ShieldCheck className="h-3 w-3" aria-hidden="true" />
              {meta.label}
            </span>
          </div>
          <p className={`mt-0.5 truncate text-[11.5px] ${faint}`}>{meta.clearanceLabel}</p>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            aria-label="Voice settings"
            aria-expanded={voiceMenuOpen}
            title="Friendly voice settings"
            onClick={() => setVoiceMenuOpen((v) => !v)}
            className={`cursor-pointer rounded-lg p-1.5 transition-colors ${
              voiceMenuOpen
                ? isBright
                  ? 'bg-neutral-100 text-black'
                  : 'bg-neutral-900 text-white'
                : `${muted} hover:text-current`
            }`}
          >
            <SlidersHorizontal className="h-4 w-4" />
          </button>
          <button
            type="button"
            aria-label="Reset conversation"
            title="Reset conversation"
            onClick={() => {
              clearBusyTimers();
              setBusyState(null);
              stopVoiceInput();
              stopSpeaking();
              setMessages([buildWelcome(role, userName, userTeam)]);
            }}
            className={`cursor-pointer rounded-lg p-1.5 transition-colors ${muted} hover:text-current`}
          >
            <RotateCcw className="h-4 w-4" />
          </button>
          {(!docked || open) && (
            <button
              type="button"
              aria-label="Close Philco"
              onClick={onClose}
              className={`cursor-pointer rounded-lg p-1.5 transition-colors ${docked ? 'lg:hidden' : ''} ${muted} hover:text-current`}
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      </header>

      {/* Friendly Voice Settings Drawer */}
      {voiceMenuOpen && (
        <div className={`border-b px-4 py-3 space-y-3 text-[12px] ${hairline} ${subSurface}`}>
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold">Philco Voice Control</span>
            <button
              type="button"
              onClick={() => {
                if (voiceSettings.chimes) playPhilcoChime('reply');
                const name = userName?.trim().split(/\s+/)[0];
                speakText(
                  'voice-preview',
                  `Hey${name ? ` ${name}` : ' there'}! I'm Philco, your friendly office mate. Just tell me what you need help with today!`
                );
              }}
              className={`cursor-pointer rounded-md border px-2.5 py-1 text-[11px] font-medium transition-colors ${chipCls}`}
            >
              Test Voice
            </button>
          </div>

          <div className="space-y-1">
            <span className={`text-[11px] font-medium ${faint}`}>Style preset</span>
            <div className="grid grid-cols-3 gap-1.5" role="group" aria-label="Voice style presets">
              {(['friendly', 'calm', 'fast'] as const).map((key) => {
                const on = voiceSettings.preset === key;
                const p = VOICE_PRESETS[key];
                return (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={on}
                    onClick={() => {
                      updateVoiceSettings({ preset: key, rate: p.rate, pitch: p.pitch });
                    }}
                    className={`cursor-pointer rounded-md border py-1.5 text-[11.5px] font-medium transition-colors ${
                      on ? `${sendBtn} border-transparent` : chipCls
                    }`}
                  >
                    {p.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <label className="block space-y-1">
              <div className="flex items-center justify-between text-[11px]">
                <span className={`font-medium ${faint}`}>Speed</span>
                <span className={muted}>{voiceSettings.rate.toFixed(2)}×</span>
              </div>
              <input
                type="range"
                min={0.75}
                max={1.3}
                step={0.01}
                value={voiceSettings.rate}
                onChange={(e) =>
                  updateVoiceSettings({ rate: parseFloat(e.target.value), preset: 'custom' })
                }
                className="w-full cursor-pointer accent-current"
              />
            </label>
            <label className="block space-y-1">
              <div className="flex items-center justify-between text-[11px]">
                <span className={`font-medium ${faint}`}>Pitch</span>
                <span className={muted}>{voiceSettings.pitch.toFixed(2)}</span>
              </div>
              <input
                type="range"
                min={0.8}
                max={1.25}
                step={0.01}
                value={voiceSettings.pitch}
                onChange={(e) =>
                  updateVoiceSettings({ pitch: parseFloat(e.target.value), preset: 'custom' })
                }
                className="w-full cursor-pointer accent-current"
              />
            </label>
          </div>

          <label className="block space-y-1">
            <span className={`text-[11px] font-medium ${faint}`}>Device voice</span>
            <select
              value={voiceSettings.voiceUri}
              onChange={(e) => updateVoiceSettings({ voiceUri: e.target.value })}
              className={`h-8 w-full rounded-lg border px-2.5 text-[12px] focus:outline-none ${inputCls}`}
            >
              <option value="">
                Auto (Best friendly voice{availableVoices[0] ? `: ${availableVoices[0].name}` : ''})
              </option>
              {availableVoices.map((v) => (
                <option key={v.voiceURI} value={v.voiceURI}>
                  {v.name} ({v.lang})
                </option>
              ))}
            </select>
          </label>

          <label className="flex cursor-pointer items-center justify-between gap-2">
            <span className={muted}>Soft chime when listening &amp; replying</span>
            <input
              type="checkbox"
              checked={voiceSettings.chimes}
              onChange={(e) => updateVoiceSettings({ chimes: e.target.checked })}
              className="h-4 w-4 cursor-pointer accent-current"
            />
          </label>

          <p className={`text-[11px] leading-snug ${faint}`}>
            Voice runs one question per click and stops automatically after speaking.
          </p>
        </div>
      )}

      {/* Philco Particle Agent Presence */}
      <div className={`border-b px-4 py-2.5 ${hairline}`}>
        <div
          className={`relative h-[132px] w-full overflow-hidden rounded-xl border bg-black ${
            isBright ? 'border-black/15' : 'border-white/15'
          }`}
        >
          {(docked || open) && (
            <ParticleAgent
              state={activeAgentState}
              level={voiceActive ? voiceLevel : undefined}
              className="absolute inset-0 h-full w-full"
            />
          )}
          <div className="pointer-events-none absolute bottom-2 left-2.5 z-10 inline-flex items-center gap-1.5 rounded-md border border-white/20 bg-black/85 px-2 py-0.5 text-[11px] font-medium text-neutral-100">
            <span className="h-1.5 w-1.5 rounded-full bg-white" />
            {agentStateLabel[activeAgentState]}
          </div>
        </div>
      </div>

      {/* Task Table Quick-Lookup Dropdown (collapsed to one line) */}
      <div className={`min-w-0 border-b ${hairline} ${isBright ? 'bg-neutral-50' : 'bg-neutral-950'}`}>
        <button
          type="button"
          aria-expanded={taskMenuOpen}
          onClick={() => setTaskMenuOpen((o) => !o)}
          className={`flex w-full cursor-pointer items-center justify-between gap-2 px-4 py-2 text-left transition-colors ${
            isBright ? 'hover:bg-neutral-100' : 'hover:bg-neutral-900'
          }`}
        >
          <span className={`truncate text-[11.5px] font-medium ${faint}`}>
            Task Table Context ({visibleTasks.length})
          </span>
          <ChevronDown
            className={`h-3.5 w-3.5 shrink-0 transition-transform ${faint} ${taskMenuOpen ? 'rotate-180' : ''}`}
            aria-hidden="true"
          />
        </button>

        {taskMenuOpen && (
          <div className={`border-t ${hairline} ${isBright ? 'bg-white' : 'bg-black'}`}>
            {visibleTasks.length > 3 && (
              <div className={`border-b px-3 py-2 ${hairline}`}>
                <div className="relative">
                  <Search className={`pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 ${faint}`} aria-hidden="true" />
                  <input
                    type="search"
                    value={taskFilter}
                    onChange={(e) => setTaskFilter(e.target.value)}
                    placeholder="Filter by ID or title..."
                    aria-label="Filter tasks"
                    className={`h-8 w-full rounded-md border pl-8 pr-2.5 text-[12px] focus:outline-none ${inputCls}`}
                  />
                </div>
              </div>
            )}
            <ul className={`max-h-[200px] divide-y overflow-y-auto ${isBright ? 'divide-black/10' : 'divide-white/10'}`}>
              {filteredTasks.map((task) => (
                <li key={task.id}>
                  <button
                    type="button"
                    onClick={() => {
                      setTaskMenuOpen(false);
                      setTaskFilter('');
                      ask(`Give me complete details for ${task.id}: ${task.title}`);
                    }}
                    className={`flex w-full min-w-0 cursor-pointer items-center justify-between gap-2.5 px-4 py-2 text-left text-[12px] transition-colors ${
                      isBright ? 'hover:bg-neutral-100' : 'hover:bg-neutral-900'
                    }`}
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <span className={`shrink-0 font-semibold ${isBright ? 'text-black' : 'text-white'}`}>
                        {task.id}
                      </span>
                      <span className={`truncate ${muted}`}>{task.title}</span>
                    </span>
                    <span className={`shrink-0 text-[10.5px] font-medium ${faint}`}>
                      {TASK_STATUS_LABEL[task.status]}
                    </span>
                  </button>
                </li>
              ))}
              {filteredTasks.length === 0 && (
                <li className={`px-4 py-3 text-[12px] ${faint}`}>
                  No tasks match &ldquo;{taskFilter}&rdquo;.
                </li>
              )}
            </ul>
          </div>
        )}
      </div>

      {/* Message Feed */}
      <div ref={feedRef} className="flex-1 min-h-0 min-w-0 space-y-3.5 overflow-y-auto overflow-x-hidden px-4 py-4">
        {messages.map((msg) => {
          if (msg.sender === 'user') {
            return (
              <div key={msg.id} className="flex min-w-0 justify-end">
                <div
                  className={`min-w-0 max-w-[85%] break-words [overflow-wrap:anywhere] rounded-xl px-3.5 py-2 text-[13.5px] leading-relaxed ${userBubble}`}
                >
                  {msg.text}
                </div>
              </div>
            );
          }

          const res = msg.response!;
          const liveMatch = res.taskId
            ? taskSource.find((t) => t.id === res.taskId)
            : undefined;
          const liveStatusLabel = liveMatch
            ? TASK_STATUS_LABEL[liveMatch.status]
            : res.taskStatusLabel;
          const canAdvance = liveMatch ? liveMatch.status !== 'filed' : false;
          const isFlagged = res.taskId ? Boolean(flaggedIds[res.taskId]) : false;

          return (
            <div
              key={msg.id}
              className={`min-w-0 overflow-hidden rounded-xl border p-3.5 space-y-2.5 ${
                res.restricted
                  ? isBright
                    ? 'border-red-300 bg-red-50/70'
                    : 'border-red-500/40 bg-red-950/35'
                  : subSurface
              }`}
            >
              <div className="flex min-w-0 items-start justify-between gap-2">
                <div className="flex min-w-0 items-center gap-2">
                  {res.restricted && (
                    <Lock
                      className={`h-3.5 w-3.5 shrink-0 ${
                        isBright ? 'text-red-700' : 'text-red-400'
                      }`}
                    />
                  )}
                  <h3
                    className={`min-w-0 break-words [overflow-wrap:anywhere] text-[13.5px] font-semibold tracking-tight ${
                      res.restricted
                        ? isBright
                          ? 'text-red-800'
                          : 'text-red-300'
                        : ''
                    }`}
                  >
                    {res.title}
                  </h3>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  {liveStatusLabel && !res.restricted && (
                    <span
                      className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                        isBright
                          ? 'border-black/15 bg-white text-neutral-800'
                          : 'border-white/20 bg-black text-neutral-200'
                      }`}
                    >
                      {liveStatusLabel}
                    </span>
                  )}
                  <button
                    type="button"
                    aria-label={speakingMsgId === msg.id ? 'Stop reading reply' : 'Read reply aloud'}
                    title={speakingMsgId === msg.id ? 'Stop reading' : 'Read aloud'}
                    onClick={() =>
                      toggleReadAloud(
                        msg.id,
                        buildSpokenReply(res)
                      )
                    }
                    className={`flex h-6 w-6 cursor-pointer items-center justify-center rounded-md border transition-colors ${
                      speakingMsgId === msg.id
                        ? sendBtn + ' border-transparent'
                        : chipCls
                    }`}
                  >
                    {speakingMsgId === msg.id ? (
                      <Square className="h-2.5 w-2.5 fill-current" aria-hidden="true" />
                    ) : (
                      <Volume2 className="h-3 w-3" aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>

              <div className={`min-w-0 break-words text-[11px] font-medium ${faint}`}>
                {res.badge}
              </div>

              <p className={`min-w-0 break-words [overflow-wrap:anywhere] text-[13px] leading-relaxed ${muted}`}>
                {res.body}
              </p>

              {res.bullets && res.bullets.length > 0 && (
                <ol className={`min-w-0 space-y-1.5 border-t pt-2.5 text-xs leading-relaxed ${hairline}`}>
                  {res.bullets.map((item, idx) => (
                    <li key={idx} className="flex min-w-0 gap-2">
                      <span className={`shrink-0 font-medium ${faint}`}>{idx + 1}.</span>
                      <span className="min-w-0 flex-1 break-words [overflow-wrap:anywhere]">{item}</span>
                    </li>
                  ))}
                </ol>
              )}

              {res.resources && res.resources.length > 0 && (
                <div className={`min-w-0 border-t pt-2 ${hairline}`}>
                  <div className={`mb-1 text-[11px] font-medium ${faint}`}>
                    References &amp; Tools
                  </div>
                  <div className="flex min-w-0 flex-wrap gap-1.5">
                    {res.resources.map((r) => (
                      <button
                        key={r}
                        type="button"
                        onClick={() => {
                          if (onNavigate) {
                            onNavigate(mapResourceToView(r, role));
                            if (!docked || open) onClose();
                          }
                        }}
                        className={`inline-flex max-w-full cursor-pointer items-center gap-1 break-words [overflow-wrap:anywhere] rounded border px-2 py-0.5 text-left text-[11px] transition-colors ${
                          isBright
                            ? 'border-black/15 bg-white text-neutral-700 hover:bg-neutral-100 hover:text-black'
                            : 'border-white/15 bg-black text-neutral-300 hover:bg-white/10 hover:text-white'
                        }`}
                      >
                        <span className="min-w-0 break-words [overflow-wrap:anywhere]">{r}</span>
                        {onNavigate && <ArrowRight className="h-2.5 w-2.5 shrink-0 opacity-60" aria-hidden="true" />}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {res.taskId && !res.restricted && (onOpenTask || onAdvanceTask || onFlagBlocker) && (
                <div className={`flex min-w-0 flex-wrap items-center gap-1.5 border-t pt-2.5 ${hairline}`}>
                  {onOpenTask && (
                    <button
                      type="button"
                      onClick={() => onOpenTask(res.taskId!)}
                      className={`cursor-pointer rounded-md border px-2.5 py-1 text-[11px] font-medium transition-colors ${chipCls}`}
                    >
                      Open Task
                    </button>
                  )}
                  {onAdvanceTask && canAdvance && (
                    <button
                      type="button"
                      onClick={() => onAdvanceTask(res.taskId!)}
                      className={`inline-flex cursor-pointer items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors ${sendBtn}`}
                    >
                      <Check className="h-3 w-3" aria-hidden="true" />
                      Advance Status
                    </button>
                  )}
                  {onFlagBlocker && (
                    <button
                      type="button"
                      onClick={() => {
                        setFlaggedIds((prev) => ({ ...prev, [res.taskId!]: true }));
                        onFlagBlocker(res.taskId!);
                      }}
                      className={`inline-flex cursor-pointer items-center gap-1 rounded-md border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                        isFlagged
                          ? isBright
                            ? 'border-red-300 bg-red-50 text-red-700'
                            : 'border-red-500/40 bg-red-950/60 text-red-300'
                          : chipCls
                      }`}
                    >
                      <TriangleAlert className="h-3 w-3" aria-hidden="true" />
                      {isFlagged ? 'Flagged' : 'Flag Blocker'}
                    </button>
                  )}
                </div>
              )}

              {res.meta && (
                <div className={`min-w-0 break-words [overflow-wrap:anywhere] border-t pt-2 text-[11px] ${hairline} ${faint}`}>
                  {res.meta}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Suggested Prompts + Input */}
      <div className={`min-w-0 border-t px-4 py-3 space-y-2.5 ${hairline}`}>
        <div className="flex min-w-0 flex-col gap-1.5">
          {meta.suggestedPrompts.slice(0, 2).map((prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => ask(prompt)}
              className={`w-full min-w-0 truncate cursor-pointer rounded-md border px-2.5 py-1.5 text-left text-[11px] transition-colors ${chipCls}`}
            >
              {prompt}
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} className="flex min-w-0 items-center gap-2">
          <input
            ref={inputRef}
            type="text"
            value={input}
            onFocus={() => setInputFocused(true)}
            onBlur={() => setInputFocused(false)}
            onChange={(e) => {
              setInput(e.target.value);
              if (voiceNotice) setVoiceNotice(null);
            }}
            placeholder={
              voiceActive
                ? 'Listening... speak your question'
                : `Ask Philco (${meta.label} scope)...`
            }
            aria-label="Ask Philco"
            className={`h-10 min-w-0 flex-1 rounded-lg border px-3.5 text-sm focus:outline-none ${inputCls}`}
          />
          <button
            type="button"
            onClick={toggleVoiceInput}
            aria-label={voiceActive ? 'Stop voice input' : 'Start voice input'}
            aria-pressed={voiceActive}
            title={voiceActive ? 'Stop listening' : 'Push to talk (manual mic)'}
            className={`flex h-10 w-10 shrink-0 cursor-pointer items-center justify-center rounded-lg border transition-colors ${
              voiceActive
                ? sendBtn + ' border-transparent'
                : chipCls
            }`}
          >
            {voiceActive ? (
              <MicOff className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Mic className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
          <button
            type="submit"
            disabled={!input.trim()}
            aria-label="Send question"
            className={`flex h-10 w-10 shrink-0 cursor-pointer items-center justify-center rounded-lg transition-colors ${sendBtn}`}
          >
            <ArrowUp className="h-4 w-4" />
          </button>
        </form>
        {voiceNotice && (
          <p
            className={`text-[11px] font-medium leading-snug ${
              isBright ? 'text-red-700' : 'text-red-400'
            }`}
            role="alert"
          >
            {voiceNotice}
          </p>
        )}
        {voiceActive && !voiceNotice && (
          <div className="flex items-center gap-2.5" role="status">
            <div className={`h-1.5 flex-1 overflow-hidden rounded-full ${isBright ? 'bg-neutral-200' : 'bg-neutral-800'}`}>
              <div
                className={`h-full rounded-full transition-[width] duration-75 ${isBright ? 'bg-black' : 'bg-white'}`}
                style={{ width: `${Math.max(8, Math.round((voiceLevel ?? 0.25) * 100))}%` }}
              />
            </div>
            <span className={`shrink-0 text-[11px] font-medium ${muted}`}>
              Listening (tap mic to send)
            </span>
          </div>
        )}
      </div>
    </aside>
  );

  // When docked on the main dashboard page: visible inline on desktop (lg:), drawer if opened on mobile (<lg)
  if (docked) {
    if (open) {
      return (
        <>
          <div className="hidden lg:relative lg:z-0 lg:isolate lg:flex lg:h-full lg:w-[360px] xl:w-[400px] lg:shrink-0 lg:overflow-hidden">
            {panelInner}
          </div>
          <div className="fixed inset-0 z-[80] flex justify-end lg:hidden">
            <div
              aria-hidden="true"
              onClick={onClose}
              className="fixed inset-0 bg-black/60"
            />
            {panelInner}
          </div>
        </>
      );
    }
    return (
      <div className="hidden lg:relative lg:z-0 lg:isolate lg:flex lg:h-full lg:w-[360px] xl:w-[400px] lg:min-w-0 lg:shrink-0 lg:overflow-hidden">
        {panelInner}
      </div>
    );
  }

  // On every other page: hidden until opened via top bar button or contextual Ask Philco trigger
  if (!open) {
    return <div className="hidden" aria-hidden="true" />;
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Philco Copilot"
      className="fixed inset-0 z-[80] flex justify-end"
    >
      <div
        aria-hidden="true"
        onClick={onClose}
        className="fixed inset-0 bg-black/60"
      />
      {panelInner}
    </div>
  );
}
