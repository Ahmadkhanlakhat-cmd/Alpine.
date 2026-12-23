import { useEffect, useState } from "react";
import { Download } from "lucide-react";

export default function InstallButton({ className = "btn btn-light text-sm" }) {
  const [promptEvent, setPromptEvent] = useState(null);
  const [installed, setInstalled] = useState(false);

  useEffect(() => {
    const standalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone;
    if (standalone) setInstalled(true);

    const onPrompt = event => {
      event.preventDefault();
      setPromptEvent(event);
    };
    const onInstalled = () => {
      setInstalled(true);
      setPromptEvent(null);
    };

    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  if (installed) return null;

  async function install() {
    if (promptEvent) {
      promptEvent.prompt();
      await promptEvent.userChoice;
      setPromptEvent(null);
      return;
    }
    alert("To install LifeLink, open the browser menu and choose Install app or Add to Home Screen.");
  }

  return (
    <button type="button" className={className} onClick={install}>
      <Download size={16}/> Install
    </button>
  );
}
