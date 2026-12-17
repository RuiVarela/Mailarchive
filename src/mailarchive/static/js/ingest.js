/* Follow the server's ingestion job. */

import { getIngestStatus, startIngest } from "./api.js";
import { IngestStatus } from "./constants.js";
import { expireLists } from "./list-store.js";
import { poll } from "./poll.js";

const POLL_MS = 1000;

const ACTIVE = [IngestStatus.QUEUED, IngestStatus.RUNNING];

// Remembered across views: the job may end while a conversation is open.
let wasActive = false;

export async function start() {
  await startIngest();
  wasActive = true;
}

// Resolves when no job is active. isNew: a job has ended well since the last call.
export async function follow(onProgress, signal) {
  const check = async () => {
    const status = await getIngestStatus(signal);
    if (ACTIVE.includes(status.status)) {
      wasActive = true;
      onProgress(status);
    }
    return status;
  };

  const status = await poll(check, (result) => !ACTIVE.includes(result.status), POLL_MS, signal);
  const isNew = wasActive && status.status === IngestStatus.IDLE;
  wasActive = false;

  if (isNew) {
    expireLists();
  }
  return { status, isNew };
}
