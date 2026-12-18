"use client";
import { Volume2, VolumeX } from "lucide-react";
import { useEffect, useState } from "react";

// Tone layers adapted from React Bits Sound Lab: Advance, Hover and Check.
// Generate locally after user activation; no samples or network requests.
const cues = {
  advance: [
    [587.33, 0, 0.004, 0.06, 0.047],
    [880, 0.055, 0.004, 0.1, 0.04],
  ],
  hover: [
    [1318.51, 0, 0.04, 0.16, 0.009],
    [880, 0, 0.05, 0.15, 0.005],
  ],
  check: [
    [783.99, 0, 0.002, 0.055, 0.033],
    [3081, 0, 0.002, 0.014, 0.005],
  ],
  finish: [
    [587.33, 0, 0.006, 0.13, 0.04],
    [880, 0.08, 0.006, 0.16, 0.045],
    [1174.66, 0.16, 0.006, 0.27, 0.032],
  ],
  error: [
    [440, 0, 0.004, 0.1, 0.04],
    [330, 0.09, 0.004, 0.16, 0.035],
  ],
};
let enabled = false,
  context: AudioContext | undefined;
export function playCue(name: keyof typeof cues) {
  if (!enabled || !window.AudioContext) return;
  try {
    const audio = (context ??= new AudioContext());
    if (audio.state === "suspended") {
      if (!navigator.userActivation?.isActive) return;
      void audio.resume().catch(() => {});
    }
    for (const [freq, offset, attack, decay, volume] of cues[name]) {
      const osc = audio.createOscillator(),
        gain = audio.createGain(),
        start = audio.currentTime + offset;
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0, start);
      gain.gain.linearRampToValueAtTime(volume, start + attack);
      gain.gain.exponentialRampToValueAtTime(0.00001, start + attack + decay);
      osc.connect(gain).connect(audio.destination);
      osc.start(start);
      osc.stop(start + attack + decay + 0.01);
    }
  } catch {
    /* Audio is optional on restricted browsers. */
  }
}

export default function SoundControl() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    try {
      enabled = localStorage.getItem("repoxray:sound") === "on";
      setOn(enabled);
    } catch {}
    let lastHover = 0;
    function hover(event: PointerEvent) {
      if (
        !enabled ||
        event.pointerType !== "mouse" ||
        !context ||
        performance.now() - lastHover < 300
      )
        return;
      const target = (event.target as Element).closest(
        ".repo,.source-row .primary",
      );
      if (!target || target.contains(event.relatedTarget as Node | null))
        return;
      lastHover = performance.now();
      playCue("hover");
    }
    function click(event: MouseEvent) {
      const target = (event.target as Element).closest("a,button,summary");
      if (!target || target.matches(".audio-toggle,:disabled")) return;
      playCue(target.matches(".repo,.primary") ? "advance" : "check");
    }
    document.addEventListener("pointerover", hover);
    document.addEventListener("click", click, true);
    return () => {
      document.removeEventListener("pointerover", hover);
      document.removeEventListener("click", click, true);
      void context?.close().catch(() => {});
      context = undefined;
    };
  }, []);
  function toggle() {
    enabled = !on;
    setOn(enabled);
    try {
      localStorage.setItem("repoxray:sound", enabled ? "on" : "off");
    } catch {}
    if (enabled) playCue("advance");
    else {
      void context?.close().catch(() => {});
      context = undefined;
    }
  }
  return (
    <button
      type="button"
      aria-label="Sound effects"
      aria-pressed={on}
      title={on ? "Mute sound effects" : "Enable sound effects"}
      onClick={toggle}
      className="audio-toggle"
    >
      {on ? <Volume2 /> : <VolumeX />}
    </button>
  );
}
