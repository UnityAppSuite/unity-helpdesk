// Words that the reply box and the Intelligence tab of a ticket share.
import { formatDate } from "./api";

export function describeSuggestion(item) {
  const layer = item.layer === "Archive" ? "Old answer" : item.layer;
  const last = item.last_used_on
    ? `last used ${formatDate(item.last_used_on)}`
    : "date not known";
  return `${layer}, ${item.match} match, ${last}.`;
}

export function draftStatus(info) {
  if (!info) return "";
  if (info.draft) return "A draft is available.";
  if (info.no_draft_because !== "No good match")
    return `${info.no_draft_because}.`;
  return info.suggestions.length
    ? "No draft: no earlier reply is close enough."
    : "No earlier reply is similar. The system learns the reply that you send.";
}
