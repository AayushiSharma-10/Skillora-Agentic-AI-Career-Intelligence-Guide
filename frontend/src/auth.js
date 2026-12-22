export function isAuthenticated() {
  return Boolean(localStorage.getItem("access_token"));
}

export function getUserEmail() {
  return localStorage.getItem("user_email") || "";
}

export function getUserName() {
  return localStorage.getItem("user_name") || "";
}

export function getUserRole() {
  return localStorage.getItem("user_role") || "";
}

export function getUserId() {
  return localStorage.getItem("user_id") || "";
}

export function getSession() {
  return {
    authenticated: isAuthenticated(),
    email: getUserEmail(),
    name: getUserName(),
    role: getUserRole(),
    userId: getUserId(),
  };
}

export function isNewUser() {
  return localStorage.getItem("new_user") === "true";
}

export function isStudent() {
  return getUserRole() === "student";
}

export function isAdmin() {
  return getUserRole() === "admin";
}

export function saveSession(token, user = {}) {
  localStorage.setItem("access_token", token);
  if (user.email) localStorage.setItem("user_email", user.email);
  if (user.name) localStorage.setItem("user_name", user.name);
  if (user.role) localStorage.setItem("user_role", user.role);
  if (user.user_id) localStorage.setItem("user_id", String(user.user_id));
  window.dispatchEvent(new Event("skillora:auth"));
}

export function clearSession() {
  localStorage.removeItem("access_token");
  localStorage.removeItem("user_email");
  localStorage.removeItem("user_name");
  localStorage.removeItem("user_role");
  localStorage.removeItem("user_id");
  localStorage.removeItem("new_user");
  window.dispatchEvent(new Event("skillora:auth"));
}

export function logout() {
  const role = getUserRole();
  clearSession();
  window.location.href = role === "admin" ? "/admin/login" : "/login";
}
