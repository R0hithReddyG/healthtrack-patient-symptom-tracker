// Every call to the server goes through request(), which turns any failure into one plain sentence.
export async function request(method, path, body, token) {
  let response, data;
  try {
    response = await fetch(path, {
      method,
      headers: { ...(body && { "Content-Type": "application/json" }), ...(token && { Authorization: `Bearer ${token}` }) },
      body: body && JSON.stringify(body),
      signal: AbortSignal.timeout(10_000),
    });
    data = await response.json().catch((error) => {
      if (error.name === "TimeoutError") throw error;
      return {};
    });
  } catch (error) {
    return { error: error.name === "TimeoutError"
      ? "The server took too long to answer, so we can't tell if that worked. Check your log before trying again."
      : "Couldn't reach the HealthTrack server. Check your internet connection and try again." };
  }
  if (response.ok) return { data };
  if (response.status === 401 && token) return { expired: true, error: "Your session has expired. Please log in again." };
  if (response.status >= 500) return { error: `Something went wrong on the server (error ${response.status}). Please try again in a moment.` };
  if (data.details) return { error: Object.values(data.details).join(" ") };
  return { error: data.error ?? `The request failed (error ${response.status}).` };
}

// Saves entries one at a time and stops at the first failure, so the caller knows exactly which are left.
export async function saveAll(entries, post) {
  const saved = [];
  for (const entry of entries) {
    const { error, expired } = await post(entry);
    if (error) return { saved, error, expired };
    saved.push(entry.description.trim());
  }
  return { saved };
}
