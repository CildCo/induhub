import { api } from "./client";
import type { ApiList } from "./client";

/**
 * Device X.509 certificate surface.
 *
 * The list endpoint never returns key material. Only the issue and rotate
 * responses carry the certificate PEM and the one-time private key; callers
 * must hand those straight to a one-time dialog and never persist or log them.
 */

export type CertificateStatus = "active" | "pending" | "revoked" | "expired";

export interface Certificate {
  id: number;
  name: string;
  serial: string;
  subject_cn: string;
  fingerprint_sha256: string;
  not_before: string;
  not_after: string;
  status: CertificateStatus;
  revoked_at: string | null;
  revoke_reason: string | null;
  created_at: string;
}

/** An issued certificate; the private key is present exactly this once. */
export interface IssuedCertificate {
  certificate_id: number;
  name: string;
  serial: string;
  subject_cn: string;
  fingerprint_sha256: string;
  certificate_pem: string;
  private_key_pem: string;
  not_before: string;
  not_after: string;
}

export interface CertificateIssueBody {
  name?: string;
  validity_days?: number;
}

export interface CertificateRotateBody extends CertificateIssueBody {
  revoke_old?: boolean;
}

export interface CertificateRevokeBody {
  reason?: string;
}

export async function listCertificates(
  deviceId: number,
  signal?: AbortSignal,
): Promise<Certificate[]> {
  const { data } = await api.get<ApiList<Certificate>>(
    `/devices/${deviceId}/certificates`,
    { signal },
  );
  return data.items;
}

export async function issueCertificate(
  deviceId: number,
  body: CertificateIssueBody = {},
  signal?: AbortSignal,
): Promise<IssuedCertificate> {
  const { data } = await api.post<IssuedCertificate>(
    `/devices/${deviceId}/certificates`,
    body,
    { signal },
  );
  return data;
}

export async function revokeCertificate(
  deviceId: number,
  certificateId: number,
  body: CertificateRevokeBody = {},
  signal?: AbortSignal,
): Promise<void> {
  await api.post(
    `/devices/${deviceId}/certificates/${certificateId}/revoke`,
    body,
    { signal },
  );
}

export async function rotateCertificate(
  deviceId: number,
  certificateId: number,
  body: CertificateRotateBody = {},
  signal?: AbortSignal,
): Promise<IssuedCertificate> {
  const { data } = await api.post<IssuedCertificate>(
    `/devices/${deviceId}/certificates/${certificateId}/rotate`,
    body,
    { signal },
  );
  return data;
}

/** Public CA certificate only; the CA private key never leaves the server. */
export async function getCaCertificate(
  signal?: AbortSignal,
): Promise<string> {
  const { data } = await api.get<{ certificate_pem: string }>("/x509/ca", {
    signal,
  });
  return data.certificate_pem;
}
