// Amazon Cognito sign-in using the public Cognito API directly (no extra libraries).
const REGION = import.meta.env.VITE_COGNITO_REGION || "ap-south-1";
const CLIENT_ID = import.meta.env.VITE_COGNITO_CLIENT_ID || "";
const ENDPOINT = `https://cognito-idp.${REGION}.amazonaws.com/`;
const STORE = "wintershield.session";

export const authConfigured = Boolean(CLIENT_ID);

const FRIENDLY = {
  UsernameExistsException: "An account with this email already exists. Try signing in.",
  NotAuthorizedException: "Incorrect email or password.",
  UserNotFoundException: "Incorrect email or password.",
  CodeMismatchException: "That code is not right. Check the email and try again.",
  ExpiredCodeException: "That code has expired. Request a new one.",
  LimitExceededException: "Too many attempts. Please wait a few minutes.",
  TooManyRequestsException: "Too many attempts. Please wait a few minutes.",
  InvalidPasswordException: "Password must be at least 8 characters with a letter and a number.",
};

export class AuthError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

async function cognito(action, body) {
  const res = await fetch(ENDPOINT, {
    method: "POST",
    headers: {
      "content-type": "application/x-amz-json-1.1",
      "x-amz-target": `AWSCognitoIdentityProviderService.${action}`,
    },
    body: JSON.stringify({ ClientId: CLIENT_ID, ...body }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const code = String(data.__type || "").split("#").pop();
    throw new AuthError(code, FRIENDLY[code] || data.message || "Sign-in service error");
  }
  return data;
}

function decode(token) {
  const part = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
  const json = decodeURIComponent(
    atob(part).split("").map((c) => "%" + c.charCodeAt(0).toString(16).padStart(2, "0")).join("")
  );
  return JSON.parse(json);
}

function save(result, refreshToken) {
  const r = result.AuthenticationResult;
  const session = {
    idToken: r.IdToken,
    refreshToken: r.RefreshToken || refreshToken,
    expiresAt: Date.now() + (r.ExpiresIn || 3600) * 1000,
  };
  try { localStorage.setItem(STORE, JSON.stringify(session)); } catch { /* private mode */ }
  memory = session;
  return userFromToken(session.idToken);
}

let memory = null;

function load() {
  if (memory) return memory;
  try { memory = JSON.parse(localStorage.getItem(STORE) || "null"); } catch { memory = null; }
  return memory;
}

export function userFromToken(idToken) {
  const c = decode(idToken);
  const groups = c["cognito:groups"] || [];
  // Only two account types exist: customers and the main admin. Old branch/partner accounts are retired.
  const role = groups.includes("admin") ? "admin" : (groups.includes("branch") || groups.includes("partner")) ? "retired" : "customer";
  return { sub: c.sub, email: c.email, name: c.name || c.email, role, branchId: c["custom:branchId"] || null };
}

export function currentUser() {
  const s = load();
  if (!s) return null;
  try { return userFromToken(s.idToken); } catch { return null; }
}

export async function getIdToken() {
  const s = load();
  if (!s) return null;
  if (Date.now() < s.expiresAt - 60000) return s.idToken;
  try {
    const r = await cognito("InitiateAuth", {
      AuthFlow: "REFRESH_TOKEN_AUTH",
      AuthParameters: { REFRESH_TOKEN: s.refreshToken },
    });
    save(r, s.refreshToken);
    return memory.idToken;
  } catch {
    signOut();
    return null;
  }
}

export async function signIn(email, password) {
  const r = await cognito("InitiateAuth", {
    AuthFlow: "USER_PASSWORD_AUTH",
    AuthParameters: { USERNAME: email.trim().toLowerCase(), PASSWORD: password },
  });
  if (r.ChallengeName === "NEW_PASSWORD_REQUIRED") return { challenge: "NEW_PASSWORD", session: r.Session };
  return { user: save(r) };
}

export async function completeNewPassword(email, session, newPassword) {
  const r = await cognito("RespondToAuthChallenge", {
    ChallengeName: "NEW_PASSWORD_REQUIRED",
    Session: session,
    ChallengeResponses: { USERNAME: email.trim().toLowerCase(), NEW_PASSWORD: newPassword },
  });
  return { user: save(r) };
}

export const signUp = (email, password, name) =>
  cognito("SignUp", {
    Username: email.trim().toLowerCase(),
    Password: password,
    UserAttributes: [{ Name: "email", Value: email.trim().toLowerCase() }, { Name: "name", Value: name.trim() }],
  });

export const confirmSignUp = (email, code) =>
  cognito("ConfirmSignUp", { Username: email.trim().toLowerCase(), ConfirmationCode: code.trim() });

export const resendCode = (email) => cognito("ResendConfirmationCode", { Username: email.trim().toLowerCase() });

export const forgotPassword = (email) => cognito("ForgotPassword", { Username: email.trim().toLowerCase() });

export const confirmForgotPassword = (email, code, password) =>
  cognito("ConfirmForgotPassword", { Username: email.trim().toLowerCase(), ConfirmationCode: code.trim(), Password: password });

export function signOut() {
  memory = null;
  try { localStorage.removeItem(STORE); } catch { /* ignore */ }
}
