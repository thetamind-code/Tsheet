import { useState } from "react";
import { Avatar, CheckIcon, PasswordRulesChecklist, passwordMeetsClientRules } from "../lib/ui";
import { ApiError, roleLabel, usersApi, type User } from "../lib/api";
import TourPreferenceSwitch from "./TourPreferenceSwitch";

interface SettingsPageProps {
  user: User;
  onUserUpdate: (user: User) => void;
}

const PROVIDER_LABEL: Record<User["auth_provider"], string> = {
  local: "Email and password",
  google: "Google OAuth",
  microsoft: "Microsoft OAuth",
};

export default function SettingsPage({ user, onUserUpdate }: SettingsPageProps) {
  const [activeSection, setActiveSection] = useState("Profile");
  const [weekStart, setWeekStart] = useState("Monday");
  const [timeFormat, setTimeFormat] = useState("24h");
  const [notifEmail, setNotifEmail] = useState(true);
  const [notifBrowser, setNotifBrowser] = useState(false);

  const [fullName, setFullName] = useState(user.full_name);
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileMessage, setProfileMessage] = useState<string | null>(null);
  const [profileError, setProfileError] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [savingPassword, setSavingPassword] = useState(false);
  const [passwordMessage, setPasswordMessage] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  const sections = ["Profile", "Preferences", "Security"];

  async function handleSaveProfile() {
    setSavingProfile(true);
    setProfileMessage(null);
    setProfileError(null);
    try {
      const updated = await usersApi.updateMe({ full_name: fullName });
      onUserUpdate(updated);
      setProfileMessage("Profile updated.");
    } catch (e) {
      setProfileError(e instanceof ApiError ? e.message : "Couldn't save changes.");
    } finally {
      setSavingProfile(false);
    }
  }

  async function handleChangePassword() {
    setPasswordMessage(null);
    setPasswordError(null);
    if (newPassword !== confirmPassword) {
      setPasswordError("New password and confirmation don't match.");
      return;
    }
    if (!passwordMeetsClientRules(newPassword)) {
      setPasswordError("Your new password doesn't meet the requirements below yet.");
      return;
    }
    setSavingPassword(true);
    try {
      await usersApi.changePassword(currentPassword, newPassword);
      setPasswordMessage("Password updated.");
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (e) {
      setPasswordError(e instanceof ApiError ? e.message : "Couldn't update password.");
    } finally {
      setSavingPassword(false);
    }
  }

  return (
    <div className="max-w-3xl mx-auto space-y-5">
      <p className="text-sm text-ink-soft">Manage your profile and preferences</p>

      <div className="flex gap-1 bg-surface border border-line rounded-md p-1 w-fit">
        {sections.map((s) => (
          <button
            key={s}
            onClick={() => setActiveSection(s)}
            className={`px-4 h-8 rounded-sm text-sm font-medium transition-colors ${
              activeSection === s ? "bg-primary text-primary-foreground" : "text-ink-soft hover:text-ink"
            }`}
          >
            {s}
          </button>
        ))}
      </div>

      {activeSection === "Profile" && (
        <div className="bg-surface border border-line rounded-lg overflow-hidden">
          <div className="px-6 py-5 border-b border-line">
            <div className="flex items-center gap-4">
              <Avatar name={user.full_name} size={56} />
              <div>
                <p className="text-base font-semibold text-ink">{user.full_name}</p>
                <p className="text-sm text-ink-soft">{roleLabel(user)}</p>
              </div>
            </div>
          </div>
          <div className="px-6 py-5 space-y-4">
            <div>
              <label className="block text-xs font-medium text-ink-soft mb-1.5">Full Name</label>
              <input
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full h-10 px-3 rounded-md border border-line text-sm text-ink focus:outline-none focus:border-primary transition-all"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-ink-soft mb-1.5">Email</label>
              <input
                type="email"
                value={user.email}
                readOnly
                className="w-full h-10 px-3 rounded-md border border-line text-sm text-ink bg-paper focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-ink-soft mb-1.5">Role</label>
              <input
                value={roleLabel(user)}
                readOnly
                className="w-full h-10 px-3 rounded-md border border-line text-sm text-ink bg-paper focus:outline-none"
              />
            </div>
            {profileMessage && <p className="text-xs text-success">{profileMessage}</p>}
            {profileError && <p className="text-xs text-danger">{profileError}</p>}
            <div className="pt-2">
              <button
                onClick={handleSaveProfile}
                disabled={savingProfile || fullName.trim() === ""}
                className="h-9 px-5 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-60"
              >
                {savingProfile ? "Saving…" : "Save Changes"}
              </button>
            </div>
          </div>
        </div>
      )}

      {activeSection === "Preferences" && (
        <div className="bg-surface border border-line rounded-lg overflow-hidden divide-y divide-line">
          <div className="px-6 py-4 flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-ink">Week Starts On</p>
              <p className="text-xs text-ink-soft mt-0.5">Controls how your timesheet week is displayed</p>
            </div>
            <select
              value={weekStart}
              onChange={(e) => setWeekStart(e.target.value)}
              className="h-9 px-3 rounded-md border border-line text-sm text-ink focus:outline-none focus:border-primary bg-surface"
            >
              <option>Monday</option>
              <option>Sunday</option>
              <option>Saturday</option>
            </select>
          </div>
          <div className="px-6 py-4 flex items-center justify-between">
            <div>
              <p className="text-sm font-medium text-ink">Time Format</p>
              <p className="text-xs text-ink-soft mt-0.5">How hours are displayed</p>
            </div>
            <div className="flex gap-1 bg-paper border border-line rounded-md p-0.5">
              {["12h", "24h"].map((f) => (
                <button
                  key={f}
                  onClick={() => setTimeFormat(f)}
                  className={`px-3 h-7 rounded-sm text-xs font-medium transition-colors ${
                    timeFormat === f ? "bg-surface shadow-sm text-ink" : "text-ink-soft"
                  }`}
                >
                  {f}
                </button>
              ))}
            </div>
          </div>
          <TourPreferenceSwitch hidden={user.is_superuser} />
          <div className="px-6 py-4">
            <p className="text-sm font-medium text-ink mb-3">Notification Preferences</p>
            <div className="space-y-3">
              {[
                { label: "Email notifications", desc: "Get notified via email on timesheet updates", value: notifEmail, set: setNotifEmail },
                { label: "Browser notifications", desc: "Show desktop push notifications", value: notifBrowser, set: setNotifBrowser },
              ].map((n) => (
                <div key={n.label} className="flex items-center justify-between">
                  <div>
                    <p className="text-sm text-ink">{n.label}</p>
                    <p className="text-xs text-ink-soft">{n.desc}</p>
                  </div>
                  <button
                    onClick={() => n.set(!n.value)}
                    className={`w-10 h-5 rounded-full transition-colors relative ${n.value ? "bg-primary" : "bg-line-strong"}`}
                  >
                    <span
                      className="absolute top-0.5 w-4 h-4 rounded-full bg-white shadow transition-all"
                      style={{ left: n.value ? "22px" : "2px" }}
                    />
                  </button>
                </div>
              ))}
            </div>
            <p className="text-[11px] text-ink-faint mt-3">
              These preferences are local to this browser — there's no server-side settings endpoint yet.
            </p>
          </div>
        </div>
      )}

      {activeSection === "Security" && (
        <div className="bg-surface border border-line rounded-lg overflow-hidden divide-y divide-line">
          {user.auth_provider === "local" ? (
            <div className="px-6 py-4">
              <p className="text-sm font-medium text-ink mb-3">Change Password</p>
              <div className="space-y-3 max-w-sm">
                <div>
                  <label className="block text-xs font-medium text-ink-soft mb-1.5">Current Password</label>
                  <input
                    type="password"
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    className="w-full h-10 px-3 rounded-md border border-line text-sm focus:outline-none focus:border-primary transition-all"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-ink-soft mb-1.5">New Password</label>
                  <input
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    className="w-full h-10 px-3 rounded-md border border-line text-sm focus:outline-none focus:border-primary transition-all"
                  />
                  <PasswordRulesChecklist password={newPassword} />
                </div>
                <div>
                  <label className="block text-xs font-medium text-ink-soft mb-1.5">Confirm New Password</label>
                  <input
                    type="password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    className="w-full h-10 px-3 rounded-md border border-line text-sm focus:outline-none focus:border-primary transition-all"
                  />
                </div>
                {passwordMessage && <p className="text-xs text-success">{passwordMessage}</p>}
                {passwordError && <p className="text-xs text-danger">{passwordError}</p>}
                <button
                  onClick={handleChangePassword}
                  disabled={savingPassword || !currentPassword || !newPassword || !confirmPassword}
                  className="h-9 px-5 rounded-md bg-primary text-primary-foreground text-sm font-semibold hover:bg-primary-hover transition-colors disabled:opacity-60"
                >
                  {savingPassword ? "Updating…" : "Update Password"}
                </button>
              </div>
            </div>
          ) : (
            <div className="px-6 py-4">
              <p className="text-sm font-medium text-ink mb-1">Password</p>
              <p className="text-xs text-ink-soft">
                This account signs in via {PROVIDER_LABEL[user.auth_provider]} and has no password to change here.
              </p>
            </div>
          )}
          <div className="px-6 py-4">
            <p className="text-sm font-medium text-ink mb-1">Authentication Method</p>
            <p className="text-xs text-ink-soft mb-3">{PROVIDER_LABEL[user.auth_provider]}</p>
            <span className="inline-flex items-center gap-1.5 text-xs text-success bg-success-bg px-2.5 py-1 rounded-sm font-medium">
              <CheckIcon size={10} />
              Active
            </span>
          </div>
        </div>
      )}

    </div>
  );
}
