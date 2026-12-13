import { AppShell, Container, Title } from "@mantine/core";
import type { ReactNode } from "react";

export function App({ children }: { children?: ReactNode }) {
  return (
    <AppShell header={{ height: 56 }} padding="md">
      <AppShell.Header p="sm">
        <Title order={3}>AgentFlorence</Title>
      </AppShell.Header>
      <AppShell.Main>
        <Container size="md">{children}</Container>
      </AppShell.Main>
    </AppShell>
  );
}
