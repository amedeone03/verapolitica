/**
 * Milestone 8 — modular follow helpers for authenticated citizens.
 * Keeps server `civic_follows` in sync when a civic session cookie is present.
 */

export function followedTopicSlugs(profile) {
  const raw = Array.isArray(profile?.followed_topic_slugs) ? profile.followed_topic_slugs : [];
  return raw.map((slug) => String(slug || "").trim().toLowerCase()).filter(Boolean).slice(0, 24);
}

export function toggleTopicFollow(profile, slug) {
  const key = String(slug || "").trim().toLowerCase();
  if (!key) return profile;
  const current = followedTopicSlugs(profile);
  const exists = current.includes(key);
  return {
    ...profile,
    followed_topic_slugs: exists
      ? current.filter((item) => item !== key)
      : [...current, key].slice(-24),
  };
}

export function renderTopicFollowChips(slugs) {
  if (!slugs?.length) {
    return `<p class="empty-note">Segui un tema dalla sua pagina (Milestone 8).</p>`;
  }
  return slugs
    .map(
      (slug) =>
        `<a class="topic-chip" href="./?view=topic&amp;slug=${encodeURIComponent(slug)}">${escapeText(slug)}</a>`
    )
    .join("");
}

export async function syncFollowToServer(api, civicAccount, targetType, targetKey, following) {
  if (!civicAccount || !api) return null;
  try {
    if (following) {
      return await api.putFollow({ target_type: targetType, target_key: String(targetKey) });
    }
    return await api.deleteFollow(targetType, String(targetKey));
  } catch {
    return null;
  }
}

function escapeText(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}
