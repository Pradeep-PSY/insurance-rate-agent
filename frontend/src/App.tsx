import {
  Activity,
  ArrowDownToLine,
  ArrowLeft,
  ArrowRight,
  BadgeCheck,
  Check,
  ChevronDown,
  CircleHelp,
  CircleUserRound,
  Copy,
  FileCheck2,
  FileText,
  Fingerprint,
  Gauge,
  History,
  KeyRound,
  LayoutDashboard,
  LoaderCircle,
  LockKeyhole,
  LogOut,
  Moon,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Sun,
  Upload,
  X,
} from "lucide-react";
import {
  createContext,
  FormEvent,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  Link,
  Navigate,
  NavLink,
  Outlet,
  Route,
  Routes,
  useNavigate,
  useParams,
} from "react-router-dom";
import { ApiError, apiRequest, getPdfObjectUrl } from "./api";
import type {
  Analysis,
  Citation,
  Evidence,
  RateComponent,
  User,
} from "./types";

const AuthContext = createContext<{
  user: User | null;
  setUser: (user: User | null) => void;
}>({ user: null, setUser: () => undefined });

function useAuth() {
  return useContext(AuthContext);
}

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);
  const [sessionError, setSessionError] = useState("");
  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    apiRequest<User>("/auth/me", { allowUnauthorized: true })
      .then((currentUser) => {
        if (active) setUser(currentUser);
      })
      .catch((error: unknown) => {
        if (active && !(error instanceof ApiError && error.status === 401)) {
          setSessionError(
            "We couldn't connect to Rater Agent. Check your API connection and try again.",
          );
        }
      })
      .finally(() => {
        if (active) setCheckingSession(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    function handleUnauthorized() {
      setUser(null);
      navigate("/login", { replace: true });
    }
    window.addEventListener("rater:unauthorized", handleUnauthorized);
    return () =>
      window.removeEventListener("rater:unauthorized", handleUnauthorized);
  }, [navigate]);

  const authValue = useMemo(() => ({ user, setUser }), [user]);
  return (
    <AuthContext.Provider value={authValue}>
      {checkingSession ? (
        <LoadingScreen label="Checking your session…" />
      ) : (
        <Routes>
          <Route
            path="/login"
            element={
              user ? (
                <Navigate to="/" replace />
              ) : (
                <AuthPage mode="login" serverError={sessionError} />
              )
            }
          />
          <Route
            path="/signup"
            element={
              user ? <Navigate to="/" replace /> : <AuthPage mode="signup" />
            }
          />
          <Route
            element={
              user ? <WorkspaceLayout /> : <Navigate to="/login" replace />
            }
          >
            <Route path="/" element={<HomePage />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/analyses/:id" element={<AnalysisPage />} />
          </Route>
          <Route
            path="*"
            element={<Navigate to={user ? "/" : "/login"} replace />}
          />
        </Routes>
      )}
    </AuthContext.Provider>
  );
}

function LoadingScreen({ label }: { label: string }) {
  return (
    <main className="loading-screen">
      <span className="brand-mark brand-mark-large">
        <ShieldCheck size={24} strokeWidth={2.2} />
      </span>
      <LoaderCircle className="spin loading-icon" size={20} />
      <p>{label}</p>
    </main>
  );
}

function AuthPage({
  mode,
  serverError: initialServerError = "",
}: {
  mode: "login" | "signup";
  serverError?: string;
}) {
  const isSignup = mode === "signup";
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState(initialServerError);
  const [submitting, setSubmitting] = useState(false);
  const { setUser } = useAuth();
  const navigate = useNavigate();

  useEffect(() => setServerError(initialServerError), [initialServerError]);

  function validate() {
    const next: Record<string, string> = {};
    if (isSignup && !name.trim()) next.name = "Please enter your name.";
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      next.email = "Enter a valid email address.";
    }
    if (password.length < (isSignup ? 8 : 1)) {
      next.password = isSignup
        ? "Password must be at least 8 characters."
        : "Enter your password.";
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setServerError("");
    if (!validate()) return;
    setSubmitting(true);
    try {
      const currentUser = await apiRequest<User>(
        `/auth/${mode === "signup" ? "signup" : "login"}`,
        {
          method: "POST",
          body: JSON.stringify(
            isSignup
              ? {
                  name: name.trim(),
                  email: email.trim().toLowerCase(),
                  password,
                }
              : { email: email.trim().toLowerCase(), password },
          ),
          allowUnauthorized: true,
        },
      );
      setUser(currentUser);
      navigate("/", { replace: true });
    } catch (error) {
      setServerError(
        error instanceof ApiError
          ? error.message
          : "We couldn't reach the server. Please try again.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-story">
        <Link
          className="brand-lockup"
          to="/login"
          aria-label="Rater Agent home"
        >
          <span className="brand-mark">
            <ShieldCheck size={21} strokeWidth={2.2} />
          </span>
          <span>
            rater<span className="brand-light">agent</span>
          </span>
        </Link>
        <div className="story-copy">
          <span className="eyebrow eyebrow-on-dark">
            <Sparkles size={13} /> POLICY INTELLIGENCE
          </span>
          <h1>
            Clarity in every
            <br />
            policy detail.
          </h1>
          <p>
            Turn complex motor policies into confident, traceable decisions.
          </p>
          <div className="story-proof">
            <div className="proof-avatars" aria-hidden="true">
              <span>R</span>
              <span>A</span>
              <span>M</span>
            </div>
            <p>
              <strong>A clearer way to rate.</strong>
              <br />
              Every fact. Every source. One place.
            </p>
          </div>
        </div>
        <div className="story-bottom">
          <span>Built for better decisions.</span>
          <span className="story-dot" />
          <span>Designed for real-world insurance.</span>
        </div>
        <span className="story-orb story-orb-one" />
        <span className="story-orb story-orb-two" />
      </section>

      <section className="auth-panel">
        <div className="auth-card">
          <div className="auth-mobile-brand">
            <span className="brand-mark">
              <ShieldCheck size={21} />
            </span>
            <span>
              rater<span className="brand-light">agent</span>
            </span>
          </div>
          <span className="eyebrow">
            WELCOME {isSignup ? "ABOARD" : "BACK"}
          </span>
          <h2>
            {isSignup ? "Create your account" : "Sign in to your workspace"}
          </h2>
          <p className="auth-subtitle">
            {isSignup
              ? "Set up your workspace to start reviewing policies."
              : "Your policy reviews, all in one place."}
          </p>
          {serverError && (
            <div className="form-alert" role="alert">
              <CircleHelp size={17} />
              {serverError}
            </div>
          )}
          <form className="auth-form" onSubmit={submit} noValidate>
            {isSignup && (
              <FormField
                label="Full name"
                name="name"
                value={name}
                onChange={setName}
                error={errors.name}
                placeholder="e.g. Alex Morgan"
                autoComplete="name"
                icon={<CircleUserRound size={17} />}
              />
            )}
            <FormField
              label="Email address"
              name="email"
              value={email}
              onChange={setEmail}
              error={errors.email}
              placeholder="you@company.com"
              autoComplete="email"
              type="email"
              icon={<Fingerprint size={17} />}
            />
            <FormField
              label="Password"
              name="password"
              value={password}
              onChange={setPassword}
              error={errors.password}
              placeholder={
                isSignup ? "At least 8 characters" : "Enter your password"
              }
              autoComplete={isSignup ? "new-password" : "current-password"}
              type="password"
              icon={<KeyRound size={17} />}
              minLength={isSignup ? 8 : undefined}
            />
            <button
              className="button button-primary auth-submit"
              type="submit"
              disabled={submitting}
            >
              {submitting ? (
                <>
                  <LoaderCircle className="spin" size={17} />{" "}
                  {isSignup ? "Creating account…" : "Signing in…"}
                </>
              ) : (
                <>
                  {isSignup ? "Create account" : "Sign in"}{" "}
                  <ArrowRight size={17} />
                </>
              )}
            </button>
          </form>
          <p className="auth-switch">
            {isSignup ? "Already have an account?" : "New to Rater Agent?"}{" "}
            <Link to={isSignup ? "/login" : "/signup"}>
              {isSignup ? "Log in" : "Create account"}
            </Link>
          </p>
          <p className="auth-footnote">
            <LockKeyhole size={13} /> Your workspace is private and secure.
          </p>
        </div>
      </section>
    </main>
  );
}

function FormField({
  label,
  name,
  value,
  onChange,
  error,
  placeholder,
  autoComplete,
  type = "text",
  icon,
  minLength,
}: {
  label: string;
  name: string;
  value: string;
  onChange: (value: string) => void;
  error?: string;
  placeholder: string;
  autoComplete: string;
  type?: string;
  icon: React.ReactNode;
  minLength?: number;
}) {
  return (
    <div className="form-field">
      <label htmlFor={name}>{label}</label>
      <div className={`input-wrap ${error ? "input-invalid" : ""}`}>
        <span className="input-icon">{icon}</span>
        <input
          id={name}
          name={name}
          type={type}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder={placeholder}
          autoComplete={autoComplete}
          minLength={minLength}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${name}-error` : undefined}
        />
      </div>
      {error && (
        <span className="field-error" id={`${name}-error`}>
          {error}
        </span>
      )}
    </div>
  );
}

function WorkspaceLayout() {
  const { user, setUser } = useAuth();
  const [darkMode, setDarkMode] = useState(
    () => localStorage.getItem("rater-theme") === "dark",
  );
  const [loggingOut, setLoggingOut] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    document.documentElement.dataset.theme = darkMode ? "dark" : "light";
    localStorage.setItem("rater-theme", darkMode ? "dark" : "light");
  }, [darkMode]);

  async function logout() {
    setLoggingOut(true);
    try {
      await apiRequest<void>("/auth/logout", {
        method: "POST",
        allowUnauthorized: true,
      });
    } catch {
      // The local session is cleared even if the cookie has already expired.
    } finally {
      setUser(null);
      setLoggingOut(false);
      navigate("/login", { replace: true });
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <Link
            className="brand-lockup workspace-brand"
            to="/"
            aria-label="Rater Agent dashboard"
          >
            <span className="brand-mark">
              <ShieldCheck size={19} strokeWidth={2.2} />
            </span>
            <span>
              rater<span className="brand-light">agent</span>
            </span>
            <span className="brand-divider" />
            <span className="brand-workspace">Workspace</span>
          </Link>
          <nav className="main-nav" aria-label="Main navigation">
            <NavLink
              to="/"
              end
              className={({ isActive }) =>
                `nav-link ${isActive ? "nav-link-active" : ""}`
              }
            >
              <LayoutDashboard size={16} /> Overview
            </NavLink>
            <NavLink
              to="/history"
              className={({ isActive }) =>
                `nav-link ${isActive ? "nav-link-active" : ""}`
              }
            >
              <History size={16} /> History
            </NavLink>
          </nav>
          <div className="topbar-actions">
            <button
              className="icon-button theme-toggle"
              onClick={() => setDarkMode((value) => !value)}
              aria-label={`Switch to ${darkMode ? "light" : "dark"} theme`}
              title={`Switch to ${darkMode ? "light" : "dark"} theme`}
            >
              {darkMode ? <Sun size={18} /> : <Moon size={18} />}
            </button>
            <span className="header-divider" />
            <div className="user-chip">
              <span className="user-avatar">
                {user?.name?.trim().charAt(0).toUpperCase() || "U"}
              </span>
              <span className="user-name">{user?.name}</span>
            </div>
            <button
              className="logout-button"
              onClick={logout}
              disabled={loggingOut}
            >
              {loggingOut ? (
                <LoaderCircle className="spin" size={16} />
              ) : (
                <LogOut size={16} />
              )}
              <span>Log out</span>
            </button>
          </div>
        </div>
      </header>
      <main className="workspace-main">
        <Outlet />
      </main>
      <footer className="workspace-footer">
        <span>Rater Agent</span>
        <span>Clear decisions start with clear facts.</span>
      </footer>
    </div>
  );
}

function HomePage() {
  const [analyses, setAnalyses] = useState<Analysis[]>([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError("");
    try {
      setAnalyses(await apiRequest<Analysis[]>("/analyses"));
    } catch (error) {
      setHistoryError(
        error instanceof Error
          ? error.message
          : "Couldn't load your previous runs.",
      );
    } finally {
      setHistoryLoading(false);
    }
  }, []);
  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  function acceptFile(file?: File) {
    setUploadError("");
    if (!file) return;
    if (
      file.type !== "application/pdf" &&
      !file.name.toLowerCase().endsWith(".pdf")
    ) {
      setSelectedFile(null);
      setUploadError("Choose a PDF file to continue.");
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setSelectedFile(null);
      setUploadError("This file is over 10 MB. Choose a smaller policy PDF.");
      return;
    }
    setSelectedFile(file);
  }

  async function uploadPolicy() {
    if (!selectedFile) return;
    setUploading(true);
    const body = new FormData();
    body.append("pdf", selectedFile);
    try {
      const result = await apiRequest<{ analysis_id: string; status: string }>(
        "/analyses",
        {
          method: "POST",
          body,
        },
      );
      navigate(`/analyses/${result.analysis_id}`);
    } catch (error) {
      setUploadError(
        error instanceof Error ? error.message : "Couldn't upload this policy.",
      );
    } finally {
      setUploading(false);
    }
  }

  const recent = analyses.slice(0, 4);
  return (
    <div className="page-wrap home-page">
      <div className="breadcrumbs">
        <span>Workspace</span>
        <span className="crumb-slash">/</span>
        <strong>Overview</strong>
      </div>
      <section className="welcome-row">
        <div>
          <span className="eyebrow">
            <span className="eyebrow-dot" /> YOUR POLICY WORKSPACE
          </span>
          <h1>
            Make every policy
            <br className="mobile-break" />{" "}
            <span className="heading-accent">make sense.</span>
          </h1>
          <p className="welcome-subtitle">
            Upload a motor policy. Get the facts, rates, and reasoning in one
            clear view.
          </p>
        </div>
        <div className="welcome-art" aria-hidden="true">
          <div className="art-ring art-ring-outer" />
          <div className="art-ring art-ring-inner" />
          <div className="art-center">
            <FileCheck2 size={29} strokeWidth={1.6} />
          </div>
          <span className="art-spark art-spark-one">
            <Sparkles size={16} />
          </span>
          <span className="art-spark art-spark-two">
            <Check size={14} />
          </span>
        </div>
      </section>

      <section className="upload-layout">
        <div className="upload-panel panel-card">
          <div className="panel-heading">
            <div className="panel-icon">
              <Upload size={19} />
            </div>
            <div>
              <h2>Start with a policy</h2>
              <p>We’ll read the details and map them to your rate grid.</p>
            </div>
          </div>
          <div
            className={`drop-zone ${dragging ? "drop-zone-active" : ""} ${selectedFile ? "drop-zone-selected" : ""}`}
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              acceptFile(event.dataTransfer.files[0]);
            }}
            onClick={() => !uploading && fileInput.current?.click()}
            onKeyDown={(event) => {
              if ((event.key === "Enter" || event.key === " ") && !uploading)
                fileInput.current?.click();
            }}
            role="button"
            tabIndex={0}
            aria-label="Choose a motor insurance policy PDF"
          >
            <input
              ref={fileInput}
              className="visually-hidden"
              type="file"
              accept="application/pdf,.pdf"
              onChange={(event) => acceptFile(event.target.files?.[0])}
            />
            {selectedFile ? (
              <>
                <div className="drop-icon drop-icon-ready">
                  <FileCheck2 size={23} />
                </div>
                <strong className="selected-filename">
                  {selectedFile.name}
                </strong>
                <span>
                  {formatBytes(selectedFile.size)}{" "}
                  <span className="file-dot">·</span> Ready to analyze
                </span>
                <button
                  type="button"
                  className="remove-file"
                  onClick={(event) => {
                    event.stopPropagation();
                    setSelectedFile(null);
                  }}
                  aria-label="Remove selected PDF"
                >
                  <X size={15} />
                </button>
              </>
            ) : (
              <>
                <div className="drop-icon">
                  <Upload size={22} />
                </div>
                <strong>Drop your policy PDF here</strong>
                <span>
                  or <span className="browse-link">browse files</span> from your
                  device
                </span>
              </>
            )}
          </div>
          <div className="upload-bottom">
            <div className="upload-hint">
              <LockKeyhole size={14} />
              <span>Private to your workspace</span>
              <span className="hint-separator">·</span>
              <span>PDF up to 10 MB</span>
            </div>
            <button
              className="button button-primary upload-button"
              disabled={!selectedFile || uploading}
              onClick={uploadPolicy}
            >
              {uploading ? (
                <>
                  <LoaderCircle className="spin" size={16} /> Uploading…
                </>
              ) : (
                <>
                  Analyze policy <ArrowRight size={16} />
                </>
              )}
            </button>
          </div>
          {uploading && (
            <div className="upload-progress">
              <div className="progress-copy">
                <span>Uploading your policy securely</span>
                <span>Please wait</span>
              </div>
              <div className="progress-track">
                <span className="progress-indeterminate" />
              </div>
            </div>
          )}
          {uploadError && (
            <div className="inline-error" role="alert">
              <CircleHelp size={16} />
              {uploadError}
            </div>
          )}
        </div>

        <aside className="trust-card">
          <div className="trust-top">
            <span className="trust-icon">
              <ShieldCheck size={20} />
            </span>
            <span className="trust-status">
              <span /> SYSTEM READY
            </span>
          </div>
          <h3>
            Built for the details
            <br />
            that matter.
          </h3>
          <p>
            Every extracted fact has a source. Every rate has a reason. Nothing
            gets guessed.
          </p>
          <div className="trust-check">
            <BadgeCheck size={17} />
            <span>Evidence-backed extraction</span>
          </div>
          <div className="trust-check">
            <Gauge size={17} />
            <span>Deterministic rate lookup</span>
          </div>
          <div className="trust-check">
            <LockKeyhole size={17} />
            <span>Your data stays yours</span>
          </div>
          <div className="trust-watermark">
            <ShieldCheck size={106} strokeWidth={0.8} />
          </div>
        </aside>
      </section>

      <section className="recent-section">
        <div className="section-heading">
          <div>
            <span className="eyebrow">YOUR WORK, AT A GLANCE</span>
            <h2>
              Previous runs{" "}
              <span className="count-pill">{analyses.length}</span>
            </h2>
          </div>
          <Link className="text-link" to="/history">
            View all runs <ArrowRight size={15} />
          </Link>
        </div>
        {historyLoading ? (
          <div className="history-loading">
            <LoaderCircle className="spin" size={18} /> Loading your previous
            runs…
          </div>
        ) : historyError ? (
          <ErrorPanel message={historyError} onRetry={loadHistory} />
        ) : recent.length === 0 ? (
          <EmptyRuns onUpload={() => fileInput.current?.click()} />
        ) : (
          <div className="recent-list">
            {recent.map((analysis, index) => (
              <AnalysisListRow
                key={analysis.id}
                analysis={analysis}
                index={index}
              />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function EmptyRuns({ onUpload }: { onUpload: () => void }) {
  return (
    <div className="empty-runs panel-card">
      <span className="empty-icon">
        <FileText size={22} />
      </span>
      <div>
        <strong>Your next clear answer starts here.</strong>
        <p>No policy reviews yet. Upload your first PDF to get started.</p>
      </div>
      <button className="button button-secondary" onClick={onUpload}>
        Choose a policy <ArrowRight size={15} />
      </button>
    </div>
  );
}

function HistoryPage() {
  const [analyses, setAnalyses] = useState<Analysis[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setAnalyses(await apiRequest<Analysis[]>("/analyses"));
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Couldn't load your history.",
      );
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="page-wrap history-page">
      <div className="breadcrumbs">
        <Link to="/">Workspace</Link>
        <span className="crumb-slash">/</span>
        <strong>History</strong>
      </div>
      <section className="page-title-row">
        <div>
          <span className="eyebrow">
            <History size={13} /> YOUR WORKSPACE
          </span>
          <h1>Run history</h1>
          <p>Every policy review, in one place.</p>
        </div>
        <Link to="/" className="button button-primary">
          <Upload size={16} /> New analysis
        </Link>
      </section>
      {loading ? (
        <div className="history-loading panel-card">
          <LoaderCircle className="spin" size={19} /> Loading your history…
        </div>
      ) : error ? (
        <ErrorPanel message={error} onRetry={load} />
      ) : analyses.length === 0 ? (
        <div className="history-empty panel-card">
          <span className="empty-icon">
            <History size={24} />
          </span>
          <h3>No runs just yet</h3>
          <p>Your completed policy reviews will show up here.</p>
          <Link className="button button-primary" to="/">
            Analyze a policy <ArrowRight size={16} />
          </Link>
        </div>
      ) : (
        <div className="history-table panel-card">
          <div className="table-caption">
            <span>
              {analyses.length} {analyses.length === 1 ? "policy" : "policies"}{" "}
              reviewed
            </span>
            <span>
              Latest first <ChevronDown size={14} />
            </span>
          </div>
          <div className="analysis-list">
            {analyses.map((analysis, index) => (
              <AnalysisListRow
                key={analysis.id}
                analysis={analysis}
                index={index}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function AnalysisListRow({
  analysis,
  index,
}: {
  analysis: Analysis;
  index: number;
}) {
  const rates = analysis.result?.rates ?? analysis.summary_rates;
  return (
    <Link
      to={`/analyses/${analysis.id}`}
      className="analysis-row"
      style={{ animationDelay: `${Math.min(index, 6) * 55}ms` }}
    >
      <span className={`file-tile file-tile-${index % 4}`}>
        <FileText size={19} />
      </span>
      <span className="analysis-main">
        <strong>{analysis.filename || "Motor policy.pdf"}</strong>
        <span>
          {analysis.insurer || "Insurer not identified"}{" "}
          <span className="row-dot">·</span> {formatDate(analysis.created_at)}
        </span>
      </span>
      <span className="analysis-rates">
        <RatePreview label="OD" rate={rates?.od} />
        <RatePreview label="TP" rate={rates?.tp} />
      </span>
      <StatusBadge status={analysis.status} />
      <ArrowRight className="row-arrow" size={17} />
    </Link>
  );
}

function RatePreview({ label, rate }: { label: string; rate?: RateComponent }) {
  let value = "—";
  if (rate?.applicability === "not_applicable") value = "N/A";
  else if (rate?.applicability === "not_published") value = "Not in grid";
  else if (rate?.status === "resolved" && typeof rate.percent === "number")
    value = `${formatRate(rate.percent)}%`;
  else if (rate?.status === "ambiguous") value = "Variable";
  else if (rate?.status === "unsupported") value = "Unsupported";
  return (
    <span className="rate-preview">
      <small>{label}</small>
      <strong>{value}</strong>
    </span>
  );
}

function AnalysisPage() {
  const { id = "" } = useParams();
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [pdfUrl, setPdfUrl] = useState("");
  const [pdfError, setPdfError] = useState("");
  const [overrideFuel, setOverrideFuel] = useState("");
  const [rerunning, setRerunning] = useState(false);
  const [rerunError, setRerunError] = useState("");
  const [retrying, setRetrying] = useState(false);
  const [retryError, setRetryError] = useState("");
  const [copied, setCopied] = useState(false);
  const navigate = useNavigate();

  const loadAnalysis = useCallback(async () => {
    try {
      const data = await apiRequest<Analysis>(
        `/analyses/${encodeURIComponent(id)}`,
      );
      setAnalysis(data);
      setError("");
      setLoading(false);
      return data;
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : "Couldn't load this policy review.",
      );
      setLoading(false);
      return null;
    }
  }, [id]);

  useEffect(() => {
    setLoading(true);
    setAnalysis(null);
    void loadAnalysis();
  }, [loadAnalysis]);

  useEffect(() => {
    if (analysis?.status !== "processing") return;
    let active = true;
    let timer: number | undefined;
    async function poll() {
      const data = await loadAnalysis();
      if (active && data?.status === "processing")
        timer = window.setTimeout(poll, 2000);
    }
    timer = window.setTimeout(poll, 2000);
    return () => {
      active = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [analysis?.status, loadAnalysis]);

  useEffect(() => {
    let active = true;
    let objectUrl = "";
    setPdfUrl("");
    setPdfError("");
    getPdfObjectUrl(`/analyses/${encodeURIComponent(id)}/pdf`)
      .then((url) => {
        objectUrl = url;
        if (active) setPdfUrl(url);
        else URL.revokeObjectURL(url);
      })
      .catch((reason: unknown) => {
        if (active)
          setPdfError(
            reason instanceof Error
              ? reason.message
              : "The PDF is unavailable.",
          );
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [id]);

  const isProcessing = analysis?.status === "processing";
  const result = analysis?.result;
  const ambiguous =
    result?.status === "ambiguous" ||
    result?.rates?.od?.status === "ambiguous" ||
    result?.rates?.tp?.status === "ambiguous";

  async function recheck() {
    if (!overrideFuel) return;
    setRerunning(true);
    setRerunError("");
    try {
      await apiRequest(`/analyses/${encodeURIComponent(id)}/rerun`, {
        method: "POST",
        body: JSON.stringify({ overrides: { fuel: overrideFuel } }),
      });
      await loadAnalysis();
    } catch (reason) {
      setRerunError(
        reason instanceof Error
          ? reason.message
          : "Couldn't re-check this policy.",
      );
    } finally {
      setRerunning(false);
    }
  }

  async function retryAnalysis() {
    if (!analysis || retrying) return;
    setRetrying(true);
    setRetryError("");
    try {
      await apiRequest(`/analyses/${encodeURIComponent(id)}/retry`, {
        method: "POST",
      });
      setAnalysis({
        ...analysis,
        status: "processing",
        facts: null,
        evidence: null,
        flags: null,
        result: null,
        error: null,
      });
      await loadAnalysis();
    } catch (reason) {
      setRetryError(
        reason instanceof Error ? reason.message : "Couldn't retry this analysis.",
      );
    } finally {
      setRetrying(false);
    }
  }

  async function copyCitations() {
    try {
      await navigator.clipboard.writeText(
        JSON.stringify(result?.citations || [], null, 2),
      );
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  if (loading)
    return (
      <div className="page-wrap">
        <div className="detail-loading panel-card">
          <LoaderCircle className="spin" size={22} />
          <div>
            <strong>Reading your policy…</strong>
            <span>Finding the facts and checking the rate grid.</span>
          </div>
        </div>
      </div>
    );
  if (error || !analysis)
    return (
      <div className="page-wrap">
        <div className="breadcrumbs">
          <Link to="/">Workspace</Link>
          <span className="crumb-slash">/</span>
          <strong>Analysis</strong>
        </div>
        <ErrorPanel
          message={error || "This analysis could not be found."}
          onRetry={() => void loadAnalysis()}
        />
      </div>
    );

  return (
    <div className="page-wrap result-page">
      <div className="breadcrumbs">
        <Link to="/">Workspace</Link>
        <span className="crumb-slash">/</span>
        <Link to="/history">History</Link>
        <span className="crumb-slash">/</span>
        <strong>Policy review</strong>
      </div>
      <div className="result-heading">
        <div className="result-file">
          <span className="file-tile file-tile-large">
            <FileText size={22} />
          </span>
          <div>
            <span className="eyebrow">POLICY REVIEW</span>
            <h1>{analysis.filename}</h1>
            <p>
              {analysis.result?.facts?.insurer
                ? String(analysis.result.facts.insurer)
                : analysis.facts?.insurer
                  ? String(analysis.facts.insurer)
                  : "Insurer not identified"}{" "}
              <span className="row-dot">·</span>{" "}
              {formatDate(analysis.created_at)}
            </p>
          </div>
        </div>
        <StatusBadge status={analysis.status} large />
      </div>

      {isProcessing ? (
        <div className="processing-banner">
          <span className="processing-pulse">
            <LoaderCircle className="spin" size={19} />
          </span>
          <div>
            <strong>Your policy is being analyzed</strong>
            <p>
              Reading policy facts and checking the rate grid. This page updates
              automatically.
            </p>
          </div>
          <span className="polling-label">
            <span /> LIVE
          </span>
        </div>
      ) : analysis.status === "failed" ? (
        <div className="notice notice-danger">
          <CircleHelp size={19} />
          <div>
            <strong>Analysis couldn’t be completed</strong>
            <p>
              {analysis.error ||
                "Something went wrong while reading this policy."}
            </p>
            <button
              className="button button-primary retry-analysis-button"
              type="button"
              disabled={retrying}
              onClick={() => void retryAnalysis()}
            >
              {retrying ? (
                <LoaderCircle className="spin" size={15} />
              ) : (
                <RotateCcw size={15} />
              )}
              {retrying ? "Retrying…" : "Retry analysis"}
            </button>
            {retryError && (
              <p className="retry-analysis-error" role="alert">
                {retryError}
              </p>
            )}
          </div>
        </div>
      ) : result &&
        (result.reason || (result.missing_facts?.length ?? 0) > 0) ? (
        <div className="notice notice-info">
          <CircleHelp size={19} />
          <div>
            <strong>Worth a closer look</strong>
            {result.reason && <p>{result.reason}</p>}
            {result.missing_facts?.length ? (
              <p>Missing facts: {result.missing_facts.join(", ")}</p>
            ) : null}
          </div>
        </div>
      ) : null}

      {result && analysis.status !== "failed" && (
        <>
          <section className="rate-grid-section">
            <div className="section-heading result-section-heading">
              <div>
                <span className="eyebrow">THE RATE CHECK</span>
                <h2>What the grid says</h2>
              </div>
              <span className="deterministic-note">
                <ShieldCheck size={14} /> Grid-backed results
              </span>
            </div>
            <div className="rate-card-grid">
              <RateCard label="OWN DAMAGE" type="od" rate={result.rates?.od} />
              <RateCard label="THIRD PARTY" type="tp" rate={result.rates?.tp} />
            </div>
            {ambiguous && (
              <div className="recheck-panel panel-card">
                <span className="recheck-icon">
                  <Sparkles size={17} />
                </span>
                <div className="recheck-copy">
                  <strong>Have a missing detail?</strong>
                  <span>
                    Try a fuel type and check the rate again. Your original
                    extraction stays unchanged.
                  </span>
                </div>
                <div className="recheck-controls">
                  <select
                    aria-label="Override fuel type"
                    value={overrideFuel}
                    onChange={(event) => setOverrideFuel(event.target.value)}
                  >
                    <option value="">Select fuel</option>
                    {[
                      "Petrol",
                      "Diesel",
                      "CNG",
                      "LPG",
                      "Electric",
                      "Hybrid",
                      "Bifuel",
                    ].map((fuel) => (
                      <option key={fuel}>{fuel}</option>
                    ))}
                  </select>
                  <button
                    className="button button-secondary"
                    disabled={!overrideFuel || rerunning}
                    onClick={recheck}
                  >
                    {rerunning ? (
                      <LoaderCircle className="spin" size={15} />
                    ) : (
                      <Activity size={15} />
                    )}{" "}
                    Re-check
                  </button>
                </div>
                {rerunError && (
                  <span className="recheck-error">{rerunError}</span>
                )}
              </div>
            )}
          </section>

          <div className="result-columns">
            <div className="result-primary-column">
              <section className="content-card panel-card">
                <div className="card-title-row">
                  <div>
                    <span className="eyebrow">POLICY DETAILS</span>
                    <h2>Extracted facts</h2>
                  </div>
                  <span className="evidence-key">
                    <span /> Source found
                  </span>
                </div>
                <FactsTable
                  facts={analysis.facts || result.facts || {}}
                  evidence={analysis.evidence || {}}
                />
                {analysis.flags && analysis.flags.length > 0 && (
                  <div className="flag-row">
                    {analysis.flags.map((flag) => (
                      <span className="flag-chip" key={flag}>
                        <CircleHelp size={12} />
                        {humanize(flag)}
                      </span>
                    ))}
                  </div>
                )}
              </section>
              <section className="content-card panel-card">
                <div className="card-title-row">
                  <div>
                    <span className="eyebrow">HOW WE GOT HERE</span>
                    <h2>Decision trace</h2>
                  </div>
                  <span className="trace-count">
                    {result.trace?.length || 0} steps
                  </span>
                </div>
                {result.trace?.length ? (
                  <ol className="trace-list">
                    {result.trace.map((item, index) => (
                      <li key={`${index}-${item}`}>
                        <span className="trace-number">
                          {String(index + 1).padStart(2, "0")}
                        </span>
                        <span>{stripOrder(item)}</span>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p className="muted-copy">No decision steps were returned.</p>
                )}
              </section>
            </div>
            <aside className="result-side-column">
              <section className="confidence-card panel-card">
                <div className="card-title-row">
                  <div>
                    <span className="eyebrow">RESULT QUALITY</span>
                    <h2>Confidence</h2>
                  </div>
                  <ConfidenceMark level={result.confidence?.level} />
                </div>
                <div
                  className={`confidence-level confidence-${slug(result.confidence?.level || "")}`}
                >
                  {humanize(result.confidence?.level || "Not available")}
                </div>
                <p>
                  {result.confidence?.reason ||
                    "No confidence details available."}
                </p>
              </section>
              {result.warnings && result.warnings.length > 0 && (
                <section className="warnings-card">
                  <div className="warning-title">
                    <CircleHelp size={17} />
                    <strong>Keep in mind</strong>
                  </div>
                  <ul>
                    {result.warnings.map((warning, index) => (
                      <li key={`${index}-${warning}`}>{warning}</li>
                    ))}
                  </ul>
                </section>
              )}
              <section className="content-card panel-card citations-card">
                <div className="card-title-row">
                  <div>
                    <span className="eyebrow">TRANSPARENT BY DESIGN</span>
                    <h2>Grid citations</h2>
                  </div>
                  <button
                    className="icon-button copy-button"
                    onClick={copyCitations}
                    aria-label="Copy citations"
                    title="Copy citations"
                  >
                    {copied ? <Check size={16} /> : <Copy size={16} />}
                  </button>
                </div>
                {result.citations?.length ? (
                  <div className="citation-list">
                    {result.citations.map((citation, index) => (
                      <CitationRow
                        key={`${index}-${citation.file}-${citation.sheet}-${citation.page}`}
                        citation={citation}
                      />
                    ))}
                  </div>
                ) : (
                  <p className="muted-copy">No grid citations available.</p>
                )}
                {result.grid && (
                  <div className="grid-fingerprint">
                    <span>
                      <FileCheck2 size={14} />
                      {result.grid.file || "Rate grid"}
                    </span>
                    {result.grid.sha256 && (
                      <code title={result.grid.sha256}>
                        SHA-256 · {result.grid.sha256.slice(0, 12)}…
                      </code>
                    )}
                  </div>
                )}
              </section>
            </aside>
          </div>
        </>
      )}

      <section className="pdf-section">
        <div className="section-heading">
          <div>
            <span className="eyebrow">BACK TO THE SOURCE</span>
            <h2>Original policy</h2>
          </div>
          {pdfUrl && (
            <a
              className="button button-secondary pdf-open-link"
              href={pdfUrl}
              target="_blank"
              rel="noreferrer"
            >
              <ArrowDownToLine size={15} /> Open PDF
            </a>
          )}
        </div>
        {pdfError ? (
          <div className="pdf-unavailable">
            <FileText size={17} />
            {pdfError}
          </div>
        ) : pdfUrl ? (
          <div className="pdf-frame-wrap">
            <iframe
              className="pdf-frame"
              src={pdfUrl}
              title="Original motor policy PDF"
            />
          </div>
        ) : (
          <div className="pdf-loading">
            <LoaderCircle className="spin" size={17} /> Loading original policy…
          </div>
        )}
      </section>
      <button className="back-history" onClick={() => navigate("/history")}>
        <ArrowLeft size={15} /> Back to history
      </button>
    </div>
  );
}

function RateCard({
  label,
  type,
  rate,
}: {
  label: string;
  type: "od" | "tp";
  rate?: RateComponent;
}) {
  const notApplicable = rate?.applicability === "not_applicable";
  const notPublished = rate?.applicability === "not_published";
  const ambiguousRate =
    rate?.applicability === "applicable" && rate.status === "ambiguous";
  const unsupported = rate?.status === "unsupported";
  return (
    <article
      className={`rate-card panel-card rate-card-${type} ${ambiguousRate ? "rate-card-ambiguous" : ""}`}
    >
      <div className="rate-card-top">
        <span className={`rate-type-icon rate-type-${type}`}>
          {type === "od" ? <ShieldCheck size={18} /> : <Activity size={18} />}
        </span>
        <span className="eyebrow">{label}</span>
        {rate?.status === "resolved" && (
          <span className="rate-verified">
            <BadgeCheck size={14} /> VERIFIED
          </span>
        )}
      </div>
      {notApplicable ? (
        <>
          <h3 className="rate-state-title">Not applicable</h3>
          <p className="rate-reason">{rate.reason}</p>
        </>
      ) : notPublished ? (
        <>
          <h3 className="rate-state-title">Not published in the grid</h3>
          <p className="rate-reason">{rate.reason}</p>
        </>
      ) : unsupported ? (
        <>
          <h3 className="rate-state-title">Unsupported</h3>
          <p className="rate-reason">
            {rate.reason || "No matching rate was found in the grid."}
          </p>
        </>
      ) : rate?.status === "resolved" && typeof rate.percent === "number" ? (
        <>
          <div className="rate-percent">
            {formatRate(rate.percent)}
            <span>%</span>
          </div>
          <p className="rate-caption">Applicable grid rate</p>
          {rate.cites?.length ? (
            <div className="rate-cite-summary">
              <FileCheck2 size={14} />
              {rate.cites.map(formatCitation).join(" · ")}
            </div>
          ) : null}
          {rate.collapsed_unknowns && rate.collapsed_unknowns.length > 0 && (
            <p className="collapsed-note">
              These did not change the rate:{" "}
              {rate.collapsed_unknowns.map(humanize).join(", ")}
            </p>
          )}
        </>
      ) : ambiguousRate ? (
        <>
          <h3 className="rate-state-title">
            Cannot be determined from the policy
          </h3>
          {rate.depends_on?.length ? (
            <p className="depends-note">
              Policy does not state:{" "}
              <strong>{rate.depends_on.map(humanize).join(", ")}</strong>
            </p>
          ) : null}
          {rate.conditional_rates?.length ? (
            <div className="conditional-table">
              <div className="conditional-head">
                <span>IF THE POLICY SAYS…</span>
                <span>RATE</span>
              </div>
              {rate.conditional_rates.map((row, index) => (
                <div
                  className="conditional-row"
                  key={`${index}-${JSON.stringify(row.if)}`}
                >
                  <span>{formatConditions(row.if)}</span>
                  <strong>{formatRate(row.percent)}%</strong>
                </div>
              ))}
            </div>
          ) : null}
          {rate.collapsed_unknowns && rate.collapsed_unknowns.length > 0 && (
            <p className="collapsed-note">
              These did not change the rate:{" "}
              {rate.collapsed_unknowns.map(humanize).join(", ")}
            </p>
          )}
        </>
      ) : (
        <>
          <h3 className="rate-state-title">No rate available</h3>
          <p className="rate-reason">
            {rate?.reason || "No rate information was returned."}
          </p>
        </>
      )}
    </article>
  );
}

function FactsTable({
  facts,
  evidence,
}: {
  facts: Record<string, unknown>;
  evidence: Record<string, Evidence>;
}) {
  const rows = flattenFacts(facts);
  if (rows.length === 0)
    return <p className="muted-copy">No policy facts were extracted.</p>;
  return (
    <div className="facts-table-wrap">
      <table className="facts-table">
        <thead>
          <tr>
            <th>FACT</th>
            <th>VALUE</th>
            <th>SOURCE</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ key, value }) => {
            const source = evidence[key];
            return (
              <tr key={key}>
                <td>{humanize(key.replace(/^premium\./, ""))}</td>
                <td className={value === null ? "fact-null" : ""}>
                  {formatFact(value)}
                </td>
                <td>
                  {source?.page ? (
                    <span className="page-source">
                      <FileText size={13} />
                      Page {source.page}
                    </span>
                  ) : (
                    <span className="no-source">—</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function flattenFacts(facts: Record<string, unknown>) {
  const rows: { key: string; value: unknown }[] = [];
  Object.entries(facts).forEach(([key, value]) => {
    if (
      key === "premium" &&
      value &&
      typeof value === "object" &&
      !Array.isArray(value)
    ) {
      Object.entries(value as Record<string, unknown>).forEach(
        ([child, childValue]) =>
          rows.push({ key: `premium.${child}`, value: childValue }),
      );
    } else rows.push({ key, value });
  });
  return rows.sort((a, b) =>
    a.key === "insurer"
      ? -1
      : b.key === "insurer"
        ? 1
        : a.key.localeCompare(b.key),
  );
}

function CitationRow({ citation }: { citation: Citation }) {
  const title = citation.file || "Rate grid";
  const reference =
    citation.sheet && citation.range
      ? `${citation.sheet} · ${citation.range}`
      : citation.page
        ? `Page ${citation.page}${citation.table ? ` · ${citation.table}` : ""}${citation.row ? ` · Row ${citation.row}` : ""}${citation.column ? ` · Column ${citation.column}` : ""}`
        : Object.entries(citation)
            .filter(([key]) => key !== "file")
            .map(([key, value]) => `${humanize(key)}: ${String(value)}`)
            .join(" · ");
  return (
    <div className="citation-row">
      <span className="citation-icon">
        <FileCheck2 size={15} />
      </span>
      <span>
        <strong>{title}</strong>
        <small>{reference || "Source reference"}</small>
      </span>
    </div>
  );
}

function StatusBadge({
  status,
  large = false,
}: {
  status: string;
  large?: boolean;
}) {
  const normalized = slug(status);
  const icon =
    normalized === "resolved" ? (
      <Check size={13} />
    ) : normalized === "processing" ? (
      <LoaderCircle className="spin" size={13} />
    ) : normalized === "ambiguous" ? (
      <CircleHelp size={13} />
    ) : normalized === "failed" ? (
      <X size={13} />
    ) : (
      <CircleHelp size={13} />
    );
  return (
    <span
      className={`status-badge status-${normalized} ${large ? "status-large" : ""}`}
    >
      {icon}
      {humanize(status)}
    </span>
  );
}

function ConfidenceMark({ level }: { level?: string }) {
  const normalized = slug(level || "");
  return (
    <span className={`confidence-mark confidence-mark-${normalized}`}>
      <BadgeCheck size={18} />
    </span>
  );
}

function ErrorPanel({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="error-panel panel-card">
      <span className="error-panel-icon">
        <CircleHelp size={19} />
      </span>
      <div>
        <strong>We hit a small snag.</strong>
        <p>{message}</p>
      </div>
      <button className="button button-secondary" onClick={onRetry}>
        Try again <ArrowRight size={15} />
      </button>
    </div>
  );
}

function formatConditions(conditions?: Record<string, unknown>) {
  if (!conditions || Object.keys(conditions).length === 0)
    return "As shown in the policy";
  return Object.entries(conditions)
    .map(([key, value]) => `${humanize(key)} = ${String(value)}`)
    .join(", ");
}

function formatCitation(citation: Citation) {
  if (citation.sheet && citation.range)
    return `${citation.sheet}!${citation.range}`;
  if (citation.page) return `${citation.file || "PDF"} · p.${citation.page}`;
  return citation.file || "Grid source";
}

function formatRate(rate: number) {
  return Number.isInteger(rate)
    ? String(rate)
    : String(Number(rate.toFixed(4)));
}

function formatFact(value: unknown): string {
  if (value === null || value === undefined || value === "")
    return "Not stated";
  if (Array.isArray(value))
    return value.length ? value.join(", ") : "None selected";
  if (typeof value === "object") return JSON.stringify(value);
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return String(value);
}

function formatDate(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("en", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function formatBytes(bytes: number) {
  return bytes < 1024 * 1024
    ? `${(bytes / 1024).toFixed(0)} KB`
    : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function humanize(value: string) {
  return value
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function slug(value: string) {
  return value.toLowerCase().replaceAll("_", "-").replaceAll(" ", "-");
}

function stripOrder(value: string) {
  return value.replace(/^\s*\d+\.\s*/, "");
}

export default App;
