import { useState } from "react";
import { ActivityIndicator, Modal, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { ApiError, reportCommonsEntry, type CommonsReportReason } from "@/api/client";
import { spacing, typography, type Palette } from "@/constants/theme";
import { useTheme, useThemedStyles } from "@/theme";

// Spec §4 (docs/specs/author-commons-takedown-spec.md). Reasons are the backend enum;
// labels are plain words. The reporter is never shown to the author.
const REASONS: { key: CommonsReportReason; label: string }[] = [
  { key: "copyright", label: "Copyright: this is my work or someone else's" },
  { key: "defamation_or_harassment", label: "Defamation or harassment" },
  { key: "harmful_or_illegal", label: "Harmful or illegal content" },
  { key: "impersonation", label: "Impersonation: pretending to be someone" },
  { key: "other", label: "Something else" },
];

const MAX_DESCRIPTION = 2000;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function CommonsReportForm(props: {
  visible: boolean;
  token: string;
  bookId: string;
  title: string;
  onClose: () => void;
  onSubmitted: () => void;
}) {
  const { visible, token, bookId, title, onClose, onSubmitted } = props;
  const theme = useTheme();
  const styles = useThemedStyles(makeStyles);
  const [reason, setReason] = useState<CommonsReportReason | null>(null);
  const [description, setDescription] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setReason(null);
    setDescription("");
    setEmail("");
    setError(null);
  };

  const close = () => {
    if (busy) return;
    reset();
    onClose();
  };

  const submit = async () => {
    if (!reason) {
      setError("Choose a reason.");
      return;
    }
    const text = description.trim();
    if (!text) {
      setError("Tell us what the problem is.");
      return;
    }
    const contact = email.trim();
    if (contact && !EMAIL_RE.test(contact)) {
      setError("That email address doesn't look right.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await reportCommonsEntry(token, bookId, {
        reason,
        description: text,
        ...(contact ? { contact_email: contact } : {}),
      });
      reset();
      onSubmitted();
    } catch (e: unknown) {
      setError(
        e instanceof ApiError && e.status === 404
          ? "This book is no longer listed."
          : "Couldn't send your report. Try again in a moment.",
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={close}>
      <View style={styles.backdrop}>
        <View style={styles.sheet} accessibilityRole="none">
          <ScrollView contentContainerStyle={styles.body}>
            <Text style={styles.heading}>{`Report “${title}”`}</Text>
            <Text style={styles.help}>
              Reports are read by the Mentible team. The author is not told who reported.
            </Text>

            <Text style={styles.label}>Reason</Text>
            {REASONS.map((r) => {
              const selected = reason === r.key;
              return (
                <Pressable
                  key={r.key}
                  accessibilityRole="radio"
                  accessibilityState={{ selected }}
                  accessibilityLabel={r.label}
                  onPress={() => setReason(r.key)}
                  style={[styles.option, selected && styles.optionSelected]}
                >
                  <Text style={styles.optionText}>{r.label}</Text>
                </Pressable>
              );
            })}

            <Text style={styles.label}>What is the problem?</Text>
            <TextInput
              accessibilityLabel="Describe the problem"
              value={description}
              onChangeText={(t) => setDescription(t.slice(0, MAX_DESCRIPTION))}
              multiline
              placeholder="Say what is wrong and, if it's a copyright claim, what work is affected."
              placeholderTextColor={theme.textSecondary}
              style={[styles.input, styles.multiline]}
            />

            <Text style={styles.label}>Your email (optional, for an update)</Text>
            <TextInput
              accessibilityLabel="Your email, optional"
              value={email}
              onChangeText={setEmail}
              autoCapitalize="none"
              keyboardType="email-address"
              placeholder="you@example.org"
              placeholderTextColor={theme.textSecondary}
              style={styles.input}
            />

            {error ? <Text style={styles.error}>{error}</Text> : null}

            <View style={styles.actions}>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Cancel report"
                onPress={close}
                disabled={busy}
                style={styles.secondary}
              >
                <Text style={styles.secondaryText}>Cancel</Text>
              </Pressable>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Send report"
                onPress={() => void submit()}
                disabled={busy}
                style={[styles.primary, busy && { opacity: 0.6 }]}
              >
                {busy ? (
                  <ActivityIndicator color={theme.primaryText} />
                ) : (
                  <Text style={styles.primaryText}>Send report</Text>
                )}
              </Pressable>
            </View>
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

const makeStyles = (c: Palette) => ({
  backdrop: { flex: 1, backgroundColor: "rgba(0,0,0,0.45)", justifyContent: "center" as const, padding: spacing.lg },
  sheet: { backgroundColor: c.surface ?? c.background, borderRadius: 12, maxHeight: "90%" as const },
  body: { padding: spacing.lg, gap: spacing.sm },
  heading: { color: c.text, fontSize: typography.sizeLg, fontWeight: "700" as const },
  help: { color: c.textSecondary, fontSize: typography.sizeSm },
  label: { color: c.text, fontSize: typography.sizeSm, fontWeight: "600" as const, marginTop: spacing.sm },
  option: { borderWidth: 1, borderColor: c.border ?? c.textSecondary, borderRadius: 8, padding: spacing.sm },
  optionSelected: { borderColor: c.primary, borderWidth: 2 },
  optionText: { color: c.text, fontSize: typography.sizeSm },
  input: {
    borderWidth: 1,
    borderColor: c.border ?? c.textSecondary,
    borderRadius: 8,
    padding: spacing.sm,
    color: c.text,
    fontSize: typography.sizeSm,
  },
  multiline: { minHeight: 96, textAlignVertical: "top" as const },
  error: { color: c.error, fontSize: typography.sizeSm },
  actions: { flexDirection: "row" as const, justifyContent: "flex-end" as const, gap: spacing.sm, marginTop: spacing.md },
  secondary: { paddingVertical: spacing.sm, paddingHorizontal: spacing.md },
  secondaryText: { color: c.textSecondary, fontSize: typography.sizeSm, fontWeight: "600" as const },
  primary: { backgroundColor: c.primary, borderRadius: 8, paddingVertical: spacing.sm, paddingHorizontal: spacing.lg },
  primaryText: { color: c.primaryText, fontWeight: "700" as const, fontSize: typography.sizeSm },
});
