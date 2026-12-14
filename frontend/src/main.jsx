import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const STUDY_DURATION_SECONDS = 15 * 60;
const ESSAY_PROMPT = "Write an essay of 200–250 words.";
const API_BASE = "http://127.0.0.1:8000";
const STUDENT_SESSION_KEY = "essay-assistant-student-session";

function readStudentSession() {
  try {
    return JSON.parse(window.localStorage.getItem(STUDENT_SESSION_KEY));
  } catch {
    return null;
  }
}

function countWords(text) {
  return (text.match(/\b[\w'-]+\b/g) || []).length;
}

function formatTime(seconds) {
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return `${minutes}:${String(remainder).padStart(2, "0")}`;
}

function ChatMessage({ message }) {
  const [copyStatus, setCopyStatus] = useState("");

  async function copyReply() {
    try {
      await navigator.clipboard.writeText(message.text);
      setCopyStatus("Copied");
    } catch {
      setCopyStatus("Copy failed");
    }
  }

  return (
    <div className={`message ${message.role}`}>
      <div>{message.text}</div>
      {message.role === "assistant" && message.created_at && (
        <button type="button" className="copy-reply" onClick={copyReply}>
          {copyStatus || "Copy"}
        </button>
      )}
    </div>
  );
}

function App() {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [essayId, setEssayId] = useState("");
  const [loggedIn, setLoggedIn] = useState(false);
  const [loginLoading, setLoginLoading] = useState(false);
  const [loginError, setLoginError] = useState("");
  const [chatSaveError, setChatSaveError] = useState("");
  const [essay, setEssay] = useState("");
  const [mode, setMode] = useState("generate");
  const [instruction, setInstruction] = useState("");
  const [selection, setSelection] = useState(null);
  const [messages, setMessages] = useState([
    { role: "assistant", text: "Hey, how can I help you?" },
  ]);
  const [remaining, setRemaining] = useState(STUDY_DURATION_SECONDS);
  const [submitted, setSubmitted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [savedText, setSavedText] = useState("Not saved yet");
  const [loading, setLoading] = useState(false);
  const textareaRef = useRef(null);
  const chatRef = useRef(null);

  useEffect(() => {
    const chat = chatRef.current;
    if (chat) chat.scrollTop = chat.scrollHeight;
  }, [messages]);
  const essayRef = useRef(essay);

  useEffect(() => {
    essayRef.current = essay;
  }, [essay]);

  useEffect(() => {
    if (!loggedIn || submitted) return undefined;
    const timer = window.setInterval(() => {
      setRemaining((value) => (value > 0 ? value - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [loggedIn, submitted]);

  useEffect(() => {
    if (!loggedIn || submitted || !essayId || !token) return undefined;
    const timer = window.setInterval(async () => {
      try {
        const res = await fetch(`${API_BASE}/essays/${essayId}`, {
          method: "PUT",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ text: essayRef.current }),
        });
        if (res.ok) {
          setSavedText(`Autosaved at ${new Date().toLocaleTimeString()}`);
        }
      } catch {
        // Keep silent on background autosave network hiccup
      }
    }, 30000);
    return () => window.clearInterval(timer);
  }, [loggedIn, submitted, essayId, token]);

  async function login(event) {
    event.preventDefault();
    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail || loginLoading) return;
    if (!/^[^@\s]+@thapar\.edu$/i.test(cleanEmail)) {
      setLoginError("Only @thapar.edu email addresses are allowed.");
      return;
    }

    setLoginLoading(true);
    setLoginError("");
    try {
      const saved = readStudentSession();
      const resume = saved?.email === cleanEmail && saved.essayId && saved.refreshToken;
      const res = await fetch(`${API_BASE}/student-sessions${resume ? "/resume" : ""}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: cleanEmail,
          ...(resume ? { refresh_token: saved.refreshToken } : {}),
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Could not open the portal.");
      }
      const data = await res.json();
      const id = resume ? saved.essayId : data.essay.id;
      try {
        window.localStorage.setItem(STUDENT_SESSION_KEY, JSON.stringify({
          email: cleanEmail,
          essayId: id,
          refreshToken: data.refresh_token,
        }));
      } catch {
        setChatSaveError("This browser could not remember your session for next time.");
      }
      if (resume) {
        const headers = { Authorization: `Bearer ${data.token}` };
        const [essayResponse, historyResponse] = await Promise.all([
          fetch(`${API_BASE}/essays/${id}`, { headers }),
          fetch(`${API_BASE}/essays/${id}/chat-history`, { headers }),
        ]);
        if (!essayResponse.ok || !historyResponse.ok) {
          throw new Error("Could not restore your saved session. Please try again.");
        }
        const savedEssay = await essayResponse.json();
        const { messages: history } = await historyResponse.json();
        setEssay(savedEssay.text);
        setSubmitted(savedEssay.status === "submitted");
        setSavedText("Draft restored");
        if (history.length) {
          setMessages(history.map((message) => ({
            role: message.role === "user" ? "student" : "assistant",
            text: message.content,
            created_at: message.created_at,
          })));
        }
      }
      setToken(data.token);
      setEssayId(id);
      setEmail(cleanEmail);
      setLoggedIn(true);
    } catch (error) {
      setLoginError(error.message || "Could not connect to backend server.");
    } finally {
      setLoginLoading(false);
    }
  }

  const latestReply = messages.findLast(
    (message) => message.role === "assistant" && message.created_at,
  );
  const modifyText = selection?.text.trim() || latestReply?.text || essay.trim();

  function recordSelection() {
    const textarea = textareaRef.current;
    if (!textarea) return;
    const start = textarea.selectionStart;
    const end = textarea.selectionEnd;
    setSelection(start === end ? null : { text: textarea.value.slice(start, end), start, end });
  }

  async function handleAiRequest(event) {
    event.preventDefault();
    const currentInstruction = instruction.trim();
    if (!currentInstruction || loading || !essayId || !token) return;

    if (mode === "modify" && !modifyText) return;

    setLoading(true);
    setMessages((current) => [
      ...current,
      { role: "student", text: currentInstruction },
      { role: "assistant", text: "Thinking...", isLoading: true },
    ]);

    let response;
    try {
      const apiResponse = await fetch(`${API_BASE}/essays/${essayId}/generate`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          mode,
          instruction: currentInstruction,
          selected_text: mode === "modify" ? modifyText : "",
          history: messages
            .filter((message) => message.created_at)
            .slice(-12)
            .map((message) => ({
              role: message.role === "student" ? "user" : "assistant",
              content: message.text.slice(0, 4000),
            })),
          essay_text: essay,
        }),
      });
      if (!apiResponse.ok) {
        const error = await apiResponse.json().catch(() => ({}));
        throw new Error(error.detail || "Could not get an AI response.");
      }
      const data = await apiResponse.json();
      response = data.output_text;
      setInstruction((current) => current.trim() === currentInstruction ? "" : current);
    } catch (error) {
      setMessages(messages);
      setChatSaveError(error.message || "Could not connect to the AI assistant.");
      setLoading(false);
      return;
    }

    const now = new Date().toISOString();
    const nextMessages = [
      ...messages
        .filter((message) => !message.isLoading)
        .map((message) => ({
          role: message.role === "student" ? "user" : "assistant",
          content: message.content ?? message.text,
          created_at: message.created_at ?? now,
        })),
      { role: "user", content: currentInstruction, created_at: now },
      { role: "assistant", content: response, created_at: now },
    ];
    setMessages(
      nextMessages.map((message) => ({
        role: message.role === "user" ? "student" : "assistant",
        text: message.content,
        created_at: message.created_at,
      })),
    );
    try {
      const saveRes = await fetch(`${API_BASE}/essays/${essayId}/chat-history`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ messages: nextMessages }),
      });
      if (!saveRes.ok) {
        const error = await saveRes.json().catch(() => ({}));
        throw new Error(error.detail || "Could not save chat history.");
      }
      setChatSaveError("");
    } catch (error) {
      setChatSaveError(error.message || "Chat history could not be saved.");
    } finally {
      setLoading(false);
    }
  }

  async function submitEssay() {
    if (submitting || !essayId || !token) return;
    const count = countWords(essay);
    if (count < 200) {
      window.alert(`The essay must contain at least 200 words. It currently has ${count}.`);
      return;
    }

    setSubmitting(true);
    try {
      const res = await fetch(`${API_BASE}/essays/${essayId}/submit`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ text: essay }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || "Could not submit essay.");
      }
      setSubmitted(true);
    } catch (error) {
      window.alert(error.message || "Failed to submit essay to the database.");
    } finally {
      setSubmitting(false);
    }
  }

  if (!loggedIn) {
    return (
      <main className="login-page">
        <form className="login-card" onSubmit={login}>
          <h1>Student Essay Assistant</h1>
          <p>Enter your Thapar email to open the essay portal.</p>
          <label htmlFor="email">Email</label>
          <input
            id="email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="name@thapar.edu"
            maxLength={254}
            title="Use your @thapar.edu email address"
            disabled={loginLoading}
            required
          />
          {loginError && <p style={{ color: "#b91c1c", marginTop: "8px" }}>{loginError}</p>}
          <button type="submit" disabled={loginLoading}>
            {loginLoading ? "Opening portal..." : "Continue"}
          </button>
        </form>
      </main>
    );
  }

  if (submitted) {
    return (
      <main className="submitted-page">
        <div className="submitted-card">
          <h1>Essay submitted</h1>
          <p>Your final essay has been recorded.</p>
          {messages.length > 1 && (
            <div className="messages" aria-label="Saved chat">
              {messages.map((message, index) => (
                <ChatMessage message={message} key={index} />
              ))}
            </div>
          )}
        </div>
      </main>
    );
  }

  const wordCount = countWords(essay);
  const validWordCount = wordCount >= 200 && wordCount <= 250;

  return (
    <main className="app-shell">
      <header>
        <div>
          <h1>Essay Assistant</h1>
          <span>{email}</span>
        </div>
        <div className="timer" aria-live="polite">
          <strong>{formatTime(remaining)}</strong>
          <span>remaining</span>
        </div>
      </header>

      <section className="workspace">
        <div className="editor-panel">
          <p className="prompt">{ESSAY_PROMPT}</p>
          <textarea
            ref={textareaRef}
            value={essay}
            onChange={(event) => {
              setEssay(event.target.value);
              setSelection(null);
            }}
            onSelect={recordSelection}
            placeholder="Start writing your essay..."
          />
          <footer>
            <span className={validWordCount ? "valid" : ""}>
              {wordCount} / 250 words{wordCount > 250 ? " (over target)" : ""}
            </span>
            <span>{savedText}</span>
            <button type="button" onClick={submitEssay} disabled={submitting}>
              {submitting ? "Submitting..." : "Submit final essay"}
            </button>
          </footer>
        </div>

        <aside className="ai-panel">
          <h2>AI Assistant</h2>
          {chatSaveError && (
            <p className="chat-save-error" role="alert">
              {chatSaveError}
            </p>
          )}
          <div className="messages" ref={chatRef}>
            {messages.map((message, index) => (
              <ChatMessage message={message} key={index} />
            ))}
          </div>

          <form onSubmit={handleAiRequest}>
            <div className="mode-switch">
              <button
                type="button"
                className={mode === "generate" ? "active" : ""}
                onClick={() => setMode("generate")}
              >
                Generate
              </button>
              <button
                type="button"
                className={mode === "modify" ? "active" : ""}
                onClick={() => setMode("modify")}
              >
                Modify
              </button>
            </div>

            {mode === "modify" && (
              <p className="selection">
                {selection?.text.trim()
                  ? `Selected: "${selection.text.slice(0, 80)}"`
                  : latestReply
                    ? "Revising the latest AI reply."
                    : essay.trim()
                      ? "Revising the whole essay. Select text to revise only that passage."
                      : "Write or generate a draft to revise."}
              </p>
            )}

            <label htmlFor="instruction">Instruction</label>
            <textarea
              id="instruction"
              value={instruction}
              onChange={(event) => setInstruction(event.target.value)}
              placeholder={
                mode === "generate"
                  ? "Write an introduction about..."
                  : "Make this more formal..."
              }
            />
            <button type="submit" disabled={!instruction.trim() || loading || (mode === "modify" && !modifyText)}>
              {loading ? "Thinking..." : "Ask AI"}
            </button>
          </form>

        </aside>
      </section>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
