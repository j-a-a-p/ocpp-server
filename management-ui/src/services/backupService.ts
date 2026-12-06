import { API_BASE_URL } from '../config';

export interface BackupDownload {
  blob: Blob;
  filename: string;
}

const fallbackFilename = () => `cloud-${new Date().toISOString().replace(/[-:]/g, '').replace('T', '-').slice(0, 15)}.db`;

/** Asks the server to generate a snapshot of the database. The answer is the file. */
export const createBackup = async (): Promise<BackupDownload> => {
  const response = await fetch(`${API_BASE_URL}/backup/`, {
    method: 'POST',
    credentials: 'include',
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    throw new Error(typeof errorData.detail === 'string' ? errorData.detail : 'Failed to create the backup');
  }

  const filename = response.headers.get('Content-Disposition')?.match(/filename="?([^";]+)"?/)?.[1] ?? fallbackFilename();
  return { blob: await response.blob(), filename };
};

/** Hands the file to the browser as a download. */
export const saveFile = ({ blob, filename }: BackupDownload): void => {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
};
