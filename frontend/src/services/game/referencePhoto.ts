const databaseName = 'duolink-final-story-reference-v1';
const photos = 'photos';

async function photoTransaction<T>(mode: IDBTransactionMode, operation: (store: IDBObjectStore) => IDBRequest<T>) {
  const database = await new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open(databaseName, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(photos);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  try {
    return await new Promise<T>((resolve, reject) => {
      const transaction = database.transaction(photos, mode);
      const request = operation(transaction.objectStore(photos));
      transaction.oncomplete = () => resolve(request.result);
      transaction.onabort = () => reject(transaction.error);
      transaction.onerror = () => reject(transaction.error);
    });
  } finally {
    database.close();
  }
}

export async function readReferencePhoto(sessionId: string): Promise<Blob | null> {
  const value: unknown = await photoTransaction('readonly', store => store.get(sessionId));
  return value instanceof Blob ? value : null;
}

export async function saveReferencePhoto(sessionId: string, photo: Blob | null) {
  if (photo) await photoTransaction('readwrite', store => store.put(photo, sessionId));
  else await photoTransaction('readwrite', store => store.delete(sessionId));
}
