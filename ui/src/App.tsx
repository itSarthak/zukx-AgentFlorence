import { Anchor, AppShell, Container, Group, Title } from "@mantine/core";
import type { ReactNode } from "react";

export function App({ children }: { children?: ReactNode }) {
  return (
    <AppShell header={{ height: 56 }} padding="md">
      <AppShell.Header p="sm">
        <Group justify="space-between">
          <Title order={3}>AgentFlorence</Title>
          <Group>
            <Anchor href="#">New run</Anchor>
            <Anchor href="#history">History</Anchor>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Main>
        <Container size={1400}>{children}</Container>
      </AppShell.Main>
    </AppShell>
  );
}
