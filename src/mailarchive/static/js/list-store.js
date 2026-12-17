/* List memory: search and loaded pages per route, so that "back" is instant.

   list (3 pages) ─open─► thread ─back─► list (3 pages, same scroll)
*/

const lists = new Map();

// { query, threads, cursor }; threads is null when they must be fetched.
export function getList(route) {
  return lists.get(route.toString()) ?? { query: "", threads: null, cursor: null };
}

export function saveList(route, list) {
  lists.set(route.toString(), list);
}

// New index: keep searches, drop results.
export function expireLists() {
  for (const [key, { query }] of lists) {
    lists.set(key, { query, threads: null, cursor: null });
  }
}
