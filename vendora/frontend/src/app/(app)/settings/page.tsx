'use client';

import { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  KeyRound,
  Plus,
  ShieldCheck,
  UserPlus,
  UserX,
} from 'lucide-react';
import {
  Button,
  EmptyState,
  ErrorBanner,
  Field,
  Modal,
  PageHeader,
  SectionCard,
  Skeleton,
  Tabs,
} from '@/components/ui/primitives';
import { useToast } from '@/components/ui/Toaster';
import { api, ApiError } from '@/lib/api';
import { ROLE_DESCRIPTION, ROLE_STYLES } from '@/lib/constants';
import { formatDateTime, formatMoney, initials } from '@/lib/format';
import { cn } from '@/lib/cn';
import { useSession } from '@/lib/useSession';
import type { Organization, User, UserRole } from '@/types/api';

type TabKey = 'organisation' | 'team' | 'permissions';

const ROLES: UserRole[] = ['ADMIN', 'BUYER', 'APPROVER'];

const PERMISSION_MATRIX: Array<{ capability: string; ADMIN: boolean; BUYER: boolean; APPROVER: boolean }> = [
  { capability: 'Create & edit vendors', ADMIN: true, BUYER: true, APPROVER: false },
  { capability: 'Create, dispatch & cancel RFQs', ADMIN: true, BUYER: true, APPROVER: false },
  { capability: 'Upload & parse quotes', ADMIN: true, BUYER: true, APPROVER: false },
  { capability: 'Draft counter-offers', ADMIN: true, BUYER: true, APPROVER: false },
  { capability: 'Send a counter-offer', ADMIN: true, BUYER: true, APPROVER: false },
  { capability: 'Create a purchase order', ADMIN: true, BUYER: true, APPROVER: false },
  { capability: 'Approve POs under the limit', ADMIN: true, BUYER: false, APPROVER: true },
  { capability: 'Approve POs above the limit', ADMIN: true, BUYER: false, APPROVER: true },
  { capability: 'Manage team & approval limit', ADMIN: true, BUYER: false, APPROVER: false },
  { capability: 'View audit trail', ADMIN: true, BUYER: true, APPROVER: true },
];

export default function SettingsPage() {
  const { toast } = useToast();
  const { user, org, refresh } = useSession();
  const [tab, setTab] = useState<TabKey>('organisation');
  const [orgForm, setOrgForm] = useState<Partial<Organization>>({});
  const [savingOrg, setSavingOrg] = useState(false);
  const [users, setUsers] = useState<User[] | null>(null);
  const [usersError, setUsersError] = useState<string | null>(null);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviting, setInviting] = useState(false);
  const [invite, setInvite] = useState({ full_name: '', email: '', role: 'BUYER' as UserRole, password: '' });
  const [inviteError, setInviteError] = useState<string | null>(null);
  const [createdCredentials, setCreatedCredentials] = useState<{
    email: string;
    full_name: string;
    temporary_password: string;
  } | null>(null);
  const isAdmin = user?.role === 'ADMIN';

  useEffect(() => {
    if (org) {
      setOrgForm({
        name: org.name,
        gstin: org.gstin,
        address: org.address,
        approval_threshold_amount: org.approval_threshold_amount,
        currency: org.currency,
      });
    }
  }, [org]);

  const loadUsers = useCallback(async () => {
    setUsersError(null);
    try {
      const res = await api.listUsers();
      setUsers(res.items);
    } catch (err) {
      setUsersError((err as Error).message);
    }
  }, []);

  useEffect(() => {
    if (tab === 'team' || tab === 'permissions') void loadUsers();
  }, [tab, loadUsers]);

  async function saveOrg(event: React.FormEvent) {
    event.preventDefault();
    setSavingOrg(true);
    try {
      await api.updateOrg({
        name: orgForm.name,
        gstin: orgForm.gstin || null,
        address: orgForm.address || null,
        approval_threshold_amount: Number(orgForm.approval_threshold_amount),
        currency: orgForm.currency,
      });
      await refresh();
      toast('Organisation updated', { variant: 'success' });
    } catch (err) {
      toast('Update failed', { variant: 'error', description: (err as Error).message });
    } finally {
      setSavingOrg(false);
    }
  }

  async function sendInvite(event: React.FormEvent) {
    event.preventDefault();
    setInviteError(null);
    setInviting(true);
    try {
      const created = await api.inviteUser({
        full_name: invite.full_name.trim(),
        email: invite.email.trim(),
        role: invite.role,
        password: invite.password || undefined,
      });
      if (created.temporary_password) {
        setCreatedCredentials({
          email: created.email,
          full_name: created.full_name,
          temporary_password: created.temporary_password,
        });
      }
      toast(`${created.full_name} added as ${created.role}`, {
        variant: 'success',
        description: created.temporary_password
          ? `Temporary password: ${created.temporary_password}`
          : 'They can sign in immediately with the password you set.',
      });
      setInviteOpen(false);
      setInvite({ full_name: '', email: '', role: 'BUYER', password: '' });
      await loadUsers();
    } catch (err) {
      const apiError = err as ApiError;
      setInviteError(apiError.message);
    } finally {
      setInviting(false);
    }
  }

  async function changeRole(target: User, role: UserRole) {
    try {
      await api.updateUser(target.id, { role });
      setUsers((current) => current?.map((item) => (item.id === target.id ? { ...item, role } : item)) ?? null);
      toast(`${target.full_name} is now ${role}`, { variant: 'success' });
    } catch (err) {
      toast('Role change failed', { variant: 'error', description: (err as Error).message });
    }
  }

  async function deactivate(target: User) {
    try {
      await api.deactivateUser(target.id);
      setUsers((current) => current?.map((item) => (item.id === target.id ? { ...item, is_active: false } : item)) ?? null);
      toast(`${target.full_name} deactivated`, { variant: 'info' });
    } catch (err) {
      const apiError = err as ApiError;
      toast(
        apiError.code === 'LAST_ADMIN' ? 'Cannot remove the last admin' : 'Deactivation failed',
        { variant: 'error', description: apiError.message },
      );
    }
  }

  return (
    <>
      <PageHeader
        title="Team & settings"
        description="Organisation profile, approval limit, and who can do what inside Vendora."
      />

      <div className="mb-4">
        <Tabs
          tabs={[
            { value: 'organisation', label: 'Organisation' },
            { value: 'team', label: 'Team', count: users?.length },
            { value: 'permissions', label: 'Permissions' },
          ]}
          value={tab}
          onChange={(value) => setTab(value as TabKey)}
        />
      </div>

      {tab === 'organisation' ? (
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <SectionCard title="Company profile" description="Appears on every purchase order you issue.">
              <form onSubmit={saveOrg} className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field label="Legal name" htmlFor="org_name">
                    <input
                      id="org_name"
                      value={orgForm.name ?? ''}
                      onChange={(event) => setOrgForm({ ...orgForm, name: event.target.value })}
                      className="vnd-input"
                      disabled={!isAdmin}
                    />
                  </Field>
                  <Field label="GSTIN" htmlFor="org_gstin">
                    <input
                      id="org_gstin"
                      value={orgForm.gstin ?? ''}
                      onChange={(event) => setOrgForm({ ...orgForm, gstin: event.target.value.toUpperCase() })}
                      className="vnd-input font-mono uppercase"
                      disabled={!isAdmin}
                    />
                  </Field>
                </div>
                <Field label="Registered address" htmlFor="org_address">
                  <textarea
                    id="org_address"
                    rows={3}
                    value={orgForm.address ?? ''}
                    onChange={(event) => setOrgForm({ ...orgForm, address: event.target.value })}
                    className="vnd-textarea"
                    disabled={!isAdmin}
                  />
                </Field>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Field
                    label="Approval limit"
                    htmlFor="org_threshold"
                    hint="POs above this need the APPROVER role"
                  >
                    <input
                      id="org_threshold"
                      type="number"
                      min={0}
                      step={1000}
                      value={orgForm.approval_threshold_amount ?? 0}
                      onChange={(event) =>
                        setOrgForm({ ...orgForm, approval_threshold_amount: Number(event.target.value) })
                      }
                      className="vnd-input font-mono tabular-nums"
                      disabled={!isAdmin}
                    />
                  </Field>
                  <Field label="Currency" htmlFor="org_currency">
                    <select
                      id="org_currency"
                      value={orgForm.currency ?? 'INR'}
                      onChange={(event) => setOrgForm({ ...orgForm, currency: event.target.value })}
                      className="vnd-select"
                      disabled={!isAdmin}
                    >
                      {['INR', 'USD', 'EUR', 'AED', 'GBP'].map((code) => (
                        <option key={code} value={code}>
                          {code}
                        </option>
                      ))}
                    </select>
                  </Field>
                </div>
                {isAdmin ? (
                  <div className="flex justify-end border-t border-border pt-3">
                    <Button type="submit" loading={savingOrg}>
                      Save changes
                    </Button>
                  </div>
                ) : (
                  <p className="border-t border-border pt-3 text-[11px] text-ink-muted">
                    Only an ADMIN can change organisation settings.
                  </p>
                )}
              </form>
            </SectionCard>
          </div>

          <div className="space-y-4">
            <SectionCard title="Plan & limits" bodyClassName="p-5">
              <dl className="space-y-2.5 text-[12px]">
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-muted">Workspace ID</dt>
                  <dd className="vnd-num truncate text-[11px]" title={org?.id}>
                    {org?.id.slice(0, 8)}…
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-muted">Currency</dt>
                  <dd className="vnd-num">{org?.currency ?? 'INR'}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-muted">Approval limit</dt>
                  <dd className="vnd-num">{formatMoney(org?.approval_threshold_amount ?? 0, org?.currency)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-muted">Created</dt>
                  <dd className="vnd-num">{formatDateTime(org?.created_at)}</dd>
                </div>
              </dl>
            </SectionCard>
            <SectionCard title="Your access" bodyClassName="p-5">
              <div className="flex items-center gap-2.5">
                <span className="flex h-9 w-9 items-center justify-center rounded-full border border-border bg-canvas text-[12px] font-semibold text-ink-secondary">
                  {user ? initials(user.full_name) : '—'}
                </span>
                <div>
                  <p className="text-[13px] font-medium text-ink">{user?.full_name}</p>
                  <p className="vnd-num text-[11px] text-ink-muted">{user?.email}</p>
                </div>
              </div>
              {user ? (
                <div className="mt-3">
                  <span className={cn(ROLE_STYLES[user.role])}>{user.role}</span>
                  <p className="mt-2 text-[11px] leading-5 text-ink-secondary">{ROLE_DESCRIPTION[user.role]}</p>
                </div>
              ) : null}
            </SectionCard>
          </div>
        </div>
      ) : null}

      {tab === 'team' ? (
        <>
          {usersError ? <ErrorBanner message={usersError} onRetry={() => void loadUsers()} /> : null}
          {createdCredentials ? (
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-card border border-accent/30 bg-accent-soft px-4 py-3">
              <div>
                <p className="text-[13px] font-medium text-ink">
                  Share one-time sign-in credentials with {createdCredentials.full_name}
                </p>
                <p className="mt-0.5 text-[12px] text-ink-secondary">
                  Email: <span className="vnd-num font-medium text-ink">{createdCredentials.email}</span> · Temporary password:{' '}
                  <code className="rounded border border-border bg-surface px-1.5 py-0.5 font-mono text-[12px] font-semibold text-ink">
                    {createdCredentials.temporary_password}
                  </code>
                </p>
              </div>
              <Button variant="secondary" onClick={() => setCreatedCredentials(null)}>
                Dismiss
              </Button>
            </div>
          ) : null}
          <SectionCard
            title="Team members"
            description="Roles are enforced server-side on every request."
            action={
              isAdmin ? (
                <Button icon={UserPlus} onClick={() => setInviteOpen(true)}>
                  Invite
                </Button>
              ) : null
            }
            bodyClassName=""
          >
            {users === null ? (
              <div className="space-y-2 p-5">
                {Array.from({ length: 3 }).map((_, index) => (
                  <Skeleton key={index} className="h-10" />
                ))}
              </div>
            ) : users.length === 0 ? (
              <div className="p-5">
                <EmptyState icon={UserPlus} title="No team members" description="Invite a buyer or approver to get started." />
              </div>
            ) : (
              <table className="vnd-table">
                <thead>
                  <tr>
                    <th>Member</th>
                    <th>Role</th>
                    <th>Status</th>
                    <th className="num">Last sign-in</th>
                    <th aria-label="Actions" />
                  </tr>
                </thead>
                <tbody>
                  {users.map((member) => (
                    <tr key={member.id}>
                      <td>
                        <div className="flex items-center gap-2.5">
                          <span className="flex h-7 w-7 items-center justify-center rounded-full border border-border bg-canvas text-[10px] font-semibold text-ink-secondary">
                            {initials(member.full_name)}
                          </span>
                          <div>
                            <p className="text-[13px] font-medium text-ink">
                              {member.full_name}
                              {member.id === user?.id ? (
                                <span className="ml-1.5 text-[10px] font-normal text-ink-muted">you</span>
                              ) : null}
                            </p>
                            <p className="vnd-num text-[11px] text-ink-muted">{member.email}</p>
                          </div>
                        </div>
                      </td>
                      <td>
                        {isAdmin ? (
                          <select
                            value={member.role}
                            onChange={(event) => void changeRole(member, event.target.value as UserRole)}
                            className="h-7 rounded-control border border-border bg-surface px-1.5 text-[11px]"
                            aria-label={`Role for ${member.full_name}`}
                          >
                            {ROLES.map((role) => (
                              <option key={role} value={role}>
                                {role}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <span className={ROLE_STYLES[member.role]}>{member.role}</span>
                        )}
                      </td>
                      <td>
                        <span className={member.is_active ? 'vnd-pill-success' : 'vnd-pill-neutral'}>
                          {member.is_active ? 'Active' : 'Disabled'}
                        </span>
                      </td>
                      <td className="num text-[11px]">
                        {member.last_login_at ? formatDateTime(member.last_login_at) : 'never'}
                      </td>
                      <td>
                        {isAdmin && member.is_active && member.id !== user?.id ? (
                          <div className="flex justify-end">
                            <button
                              type="button"
                              onClick={() => void deactivate(member)}
                              className="rounded p-1.5 text-ink-muted hover:bg-danger-soft hover:text-danger"
                              aria-label={`Deactivate ${member.full_name}`}
                            >
                              <UserX size={13} />
                            </button>
                          </div>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </SectionCard>
        </>
      ) : null}

      {tab === 'permissions' ? (
        <SectionCard
          title="Role matrix"
          description="Vendora enforces these rules in the API — the UI only mirrors them."
          bodyClassName=""
        >
          <div className="overflow-x-auto">
            <table className="vnd-table">
              <thead>
                <tr>
                  <th>Capability</th>
                  <th className="text-center">Admin</th>
                  <th className="text-center">Buyer</th>
                  <th className="text-center">Approver</th>
                </tr>
              </thead>
              <tbody>
                {PERMISSION_MATRIX.map((row) => (
                  <tr key={row.capability}>
                    <td className="text-[13px] text-ink">{row.capability}</td>
                    {(['ADMIN', 'BUYER', 'APPROVER'] as const).map((role) => (
                      <td key={role} className="text-center">
                        {row[role] ? (
                          <CheckCircle2 size={14} className="mx-auto text-success" aria-label="allowed" />
                        ) : (
                          <span className="text-ink-muted" aria-label="not allowed">
                            —
                          </span>
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap gap-4 border-t border-border px-4 py-3">
            <p className="flex items-center gap-1.5 text-[11px] text-ink-secondary">
              <ShieldCheck size={12} className="text-accent" aria-hidden /> Tenant isolation enforced on every query
            </p>
            <p className="flex items-center gap-1.5 text-[11px] text-ink-secondary">
              <KeyRound size={12} className="text-accent" aria-hidden /> Human approval required above the limit
            </p>
          </div>
        </SectionCard>
      ) : null}

      <Modal
        open={inviteOpen}
        onClose={() => setInviteOpen(false)}
        title="Invite a teammate"
        description="Assign the narrowest role that lets them do their job."
        footer={
          <>
            <Button variant="secondary" onClick={() => setInviteOpen(false)} disabled={inviting}>
              Cancel
            </Button>
            <Button form="invite-form" type="submit" loading={inviting} icon={Plus}>
              Add member
            </Button>
          </>
        }
      >
        <form id="invite-form" onSubmit={sendInvite} className="space-y-3">
          {inviteError ? (
            <div role="alert" className="rounded-control border border-danger-border bg-danger-soft px-3 py-2 text-[12px] font-medium text-danger">
              {inviteError}
            </div>
          ) : null}
          <Field label="Full name" htmlFor="invite_name" required>
            <input
              id="invite_name"
              required
              value={invite.full_name}
              onChange={(event) => setInvite({ ...invite, full_name: event.target.value })}
              className="vnd-input"
            />
          </Field>
          <Field label="Email" htmlFor="invite_email" required>
            <input
              id="invite_email"
              type="email"
              required
              value={invite.email}
              onChange={(event) => setInvite({ ...invite, email: event.target.value })}
              className="vnd-input"
            />
          </Field>
          <Field label="Role" htmlFor="invite_role" required hint={ROLE_DESCRIPTION[invite.role]}>
            <select
              id="invite_role"
              value={invite.role}
              onChange={(event) => setInvite({ ...invite, role: event.target.value as UserRole })}
              className="vnd-select"
            >
              {ROLES.map((role) => (
                <option key={role} value={role}>
                  {role}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Temporary password" htmlFor="invite_password" hint="Leave blank to generate one">
            <input
              id="invite_password"
              type="text"
              minLength={8}
              value={invite.password}
              onChange={(event) => setInvite({ ...invite, password: event.target.value })}
              className="vnd-input font-mono"
              placeholder="Vendora@2026"
            />
          </Field>
        </form>
      </Modal>
    </>
  );
}
