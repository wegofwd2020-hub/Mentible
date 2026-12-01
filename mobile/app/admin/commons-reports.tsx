import React, { useCallback, useState } from "react";
import { ActivityIndicator, FlatList, Pressable, Text, View } from "react-native";
import { Redirect, useFocusEffect } from "expo-router";
import { useAuth } from "@/auth/AuthProvider";
import { useAccount } from "@/hooks/useAccount";
import {
  listCommonsReports,
  restoreCommonsEntry,
  triageCommonsReport,
  type CommonsReportRow,
  type CommonsTriageAction,
} from "@/api/adminClient";
import { PageContainer } from "@/components/PageContainer";
import { Alert } from "@/lib/alert";
import { radius, spacing, typography, type Palette } from "@/constants/theme";
import { useTheme, useThemedStyles } from "@/theme";

// Spec §6 (docs/specs/author-commons-takedown-spec.md). Open member reports on Author
// Commons. Dismiss closes a report; Flag hides the listing pending review; Remove takes it
// down; Restore brings a flagged listing back. Every action is audited by the backend.

const REASON_LABELS: Record<string, string> = {
  copyright: "Copyright",
  defamation_or_harassment: "Defamation or harassment",
  harmful_or_illegal: "Harmful or illegal",
  impersonation: "Impersonation",
  other: "Other",
};

const STATUS_LABELS: Record<string, string> = {
  live: "Live",
  hidden: "Hidden by author",
  flagged: "Flagged",
  removed: "Removed",
};

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

// Which actions make sense for a listing in this state. A removed or missing listing
// can only be dismissed.
function allowed(status: string | null): { flag: boolean; remove: boolean; restore: boolean } {
  return {
    flag: status === "live",
    remove: status === "live" || status === "hidden" || status === "flagged",
    restore: status === "flagged",
  };
}

export default function CommonsReportsScreen() {
  const theme = useTheme();
  const styles = useThemedStyles(makeStyles);
  const { status, accessToken } = useAuth();
  const { account } = useAccount();
  const isAdmin = account?.is_super_admin === true;

  const [items, setItems] = useState<CommonsReportRow[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!accessToken) return;
    setLoading(true);
    setError(null);
    try {
      const res = await listCommonsReports(accessToken, 1);
      setItems(res.items);
      setTotal(res.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn’t load reports.");
    } finally {
      setLoading(false);
    }
  }, [accessToken]);

  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );

  if (status === "unavailable") return <Redirect href="/settings" />;
  if (status === "signed_out" || status === "loading") return <Redirect href="/sign-in" />;
  if (account && !isAdmin) return <Redirect href="/settings" />;

  const fail = (e: unknown) =>
    Alert.alert("Couldn’t update", e instanceof Error ? e.message : "Please try again.");

  // A closed report leaves the list. Reload so the book state shown is current.
  const runTriage = (row: CommonsReportRow, action: CommonsTriageAction) => {
    if (!accessToken) return;
    setBusyId(row.id);
    triageCommonsReport(accessToken, row.id, action)
      .then(() => {
        setItems((prev) => prev.filter((r) => r.id !== row.id));
        setTotal((t) => Math.max(0, t - 1));
        void load();
      })
      .catch(fail)
      .finally(() => setBusyId(null));
  };

  const confirmTriage = (row: CommonsReportRow, action: CommonsTriageAction) => {
    if (action === "dismiss") {
      runTriage(row, action);
      return;
    }
    const title = row.title ?? "this book";
    const copy =
      action === "flag"
        ? `Hide “${title}” from Author Commons while it is reviewed? The author can't republish until you restore it.`
        : `Remove “${title}” from Author Commons? The author cannot republish it. Their Library copy is not affected.`;
    Alert.alert(action === "flag" ? "Flag this listing?" : "Remove this listing?", copy, [
      { text: "Cancel", style: "cancel" },
      {
        text: action === "flag" ? "Flag" : "Remove",
        style: "destructive",
        onPress: () => runTriage(row, action),
      },
    ]);
  };

  const confirmRestore = (row: CommonsReportRow) => {
    if (!accessToken || !row.title) return;
    Alert.alert("Restore this listing?", `“${row.title}” will be visible on Author Commons again.`, [
      { text: "Cancel", style: "cancel" },
      {
        text: "Restore",
        onPress: () => {
          setBusyId(row.id);
          restoreCommonsEntry(accessToken, row.book_id)
            .then(() => void load())
            .catch(fail)
            .finally(() => setBusyId(null));
        },
      },
    ]);
  };

  return (
    <PageContainer style={{ flex: 1 }}>
      <View style={{ paddingBottom: spacing.md }}>
        <Text style={styles.title}>Author Commons reports</Text>
        <Text style={styles.sub}>
          {total} open {total === 1 ? "report" : "reports"}
        </Text>
      </View>

      {loading && items.length === 0 ? (
        <ActivityIndicator color={theme.primary} style={{ marginTop: spacing.xl }} />
      ) : error ? (
        <Text style={styles.error}>{error}</Text>
      ) : (
        <FlatList
          style={{ flex: 1 }}
          data={items}
          keyExtractor={(r) => r.id}
          contentContainerStyle={{ paddingBottom: spacing.xl }}
          onRefresh={load}
          refreshing={loading}
          renderItem={({ item }) => {
            const can = allowed(item.book_status);
            const busy = busyId === item.id;
            return (
              <View style={styles.card}>
                <Text style={styles.cardTitle} numberOfLines={2}>
                  {item.title ?? "(listing no longer available)"}
                </Text>
                <Text style={styles.meta}>
                  {(STATUS_LABELS[item.book_status ?? ""] ?? "Gone") +
                    " · " +
                    (REASON_LABELS[item.reason] ?? item.reason) +
                    " · " +
                    formatDate(item.created_at)}
                </Text>
                <Text style={styles.desc}>{item.description}</Text>
                {item.contact_email ? (
                  <Text style={styles.meta}>Reporter asked for an update: {item.contact_email}</Text>
                ) : null}

                <View style={styles.actions}>
                  <ActionButton label="Dismiss" onPress={() => confirmTriage(item, "dismiss")} busy={busy} styles={styles} />
                  {can.flag ? (
                    <ActionButton label="Flag" onPress={() => confirmTriage(item, "flag")} busy={busy} styles={styles} />
                  ) : null}
                  {can.restore ? (
                    <ActionButton label="Restore" onPress={() => confirmRestore(item)} busy={busy} styles={styles} />
                  ) : null}
                  {can.remove ? (
                    <ActionButton
                      label="Remove"
                      destructive
                      onPress={() => confirmTriage(item, "remove")}
                      busy={busy}
                      styles={styles}
                    />
                  ) : null}
                </View>
              </View>
            );
          }}
          ListEmptyComponent={<Text style={styles.meta}>No open reports.</Text>}
        />
      )}
    </PageContainer>
  );
}

function ActionButton({
  label,
  onPress,
  busy,
  destructive,
  styles,
}: {
  label: string;
  onPress: () => void;
  busy: boolean;
  destructive?: boolean;
  styles: ReturnType<typeof makeStyles>;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      disabled={busy}
      onPress={onPress}
      style={[styles.action, destructive && styles.actionDestructive, busy && { opacity: 0.5 }]}
    >
      <Text style={[styles.actionText, destructive && styles.actionTextDestructive]}>{label}</Text>
    </Pressable>
  );
}

const makeStyles = (c: Palette) => ({
  title: { color: c.text, fontSize: typography.sizeXxl, fontWeight: "700" as const },
  sub: { color: c.textSecondary, fontSize: typography.sizeSm, marginBottom: spacing.md },
  card: {
    backgroundColor: c.surface,
    borderColor: c.border,
    borderWidth: 1,
    borderRadius: radius.md,
    padding: spacing.md,
    marginBottom: spacing.sm,
    gap: spacing.xs,
  },
  cardTitle: { color: c.text, fontSize: typography.sizeMd, fontWeight: "600" as const },
  desc: { color: c.text, fontSize: typography.sizeSm },
  meta: { color: c.textMuted, fontSize: typography.sizeXs },
  actions: { flexDirection: "row" as const, flexWrap: "wrap" as const, gap: spacing.sm, marginTop: spacing.sm },
  action: {
    borderColor: c.border,
    borderWidth: 1,
    borderRadius: radius.sm,
    paddingVertical: spacing.xs,
    paddingHorizontal: spacing.md,
  },
  actionDestructive: { borderColor: c.error },
  actionText: { color: c.text, fontSize: typography.sizeSm, fontWeight: "600" as const },
  actionTextDestructive: { color: c.error },
  error: { color: c.error, fontSize: typography.sizeSm, marginTop: spacing.md },
});
