import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { RefreshStatusButton } from "@/components/refresh-status-button";
import { fetchLabStatus } from "@/lib/engine";

const PROVIDER_LABELS = {
  mock: "Mock",
  openai: "OpenAI",
  mistral: "Mistral",
} as const;

export async function EngineStatus() {
  const result = await fetchLabStatus();

  if (!result.ok) {
    return (
      <Alert variant="destructive">
        <AlertTitle>Engine offline</AlertTitle>
        <AlertDescription className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <span>{result.error}</span>
          <RefreshStatusButton />
        </AlertDescription>
      </Alert>
    );
  }

  const { data } = result;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={data.mock_mode ? "secondary" : "default"}>
            {data.mock_mode ? "Mock mode" : "Live keys detected"}
          </Badge>
          <Badge variant="outline">Default: {data.default_provider}</Badge>
          <Badge variant={data.harness_ready ? "default" : "outline"}>
            {data.harness_ready ? "Harness ready" : "Harness pending"}
          </Badge>
          <Badge variant={data.experiments_ready ? "default" : "outline"}>
            {data.experiments_ready ? "Experiments ready" : "Experiments pending"}
          </Badge>
        </div>
        <RefreshStatusButton />
      </div>

      {data.mock_mode ? (
        <Alert>
          <AlertTitle>Running without API keys</AlertTitle>
          <AlertDescription>
            Mock agents are available now. Add OPENAI_API_KEY or MISTRAL_API_KEY
            to .env when you want live model calls. Keys stay on the engine and
            never ship to the browser.
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="grid gap-3 md:grid-cols-3">
        {data.providers.map((provider) => (
          <Card key={provider.name} size="sm">
            <CardHeader>
              <CardTitle className="flex items-center justify-between gap-2">
                {PROVIDER_LABELS[provider.name]}
                <Badge variant={provider.available ? "default" : "outline"}>
                  {provider.available ? "Ready" : "Waiting"}
                </Badge>
              </CardTitle>
              <CardDescription>{provider.default_model}</CardDescription>
            </CardHeader>
            <CardContent className="text-muted-foreground">
              {provider.available
                ? "This provider can take completion requests."
                : (provider.reason ?? "Unavailable")}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
