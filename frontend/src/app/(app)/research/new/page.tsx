"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Button, Card, ErrorBanner, PageHeader, inputClass } from "@/components/ui";
import { api } from "@/lib/api";
import { SERVICE_NAMES, type Project, type ServiceName } from "@/types/api";

export default function NewResearchPage() {
  const router = useRouter();
  const [country, setCountry] = useState("United Kingdom");
  const [city, setCity] = useState("");
  const [targetCount, setTargetCount] = useState(10);
  const [specialty, setSpecialty] = useState("");
  const [services, setServices] = useState<ServiceName[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  function toggle(service: ServiceName) {
    setServices((prev) => (prev.includes(service) ? prev.filter((s) => s !== service) : [...prev, service]));
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const project = await api<Project>("/research/projects", {
        method: "POST",
        body: {
          country: country.trim(),
          city: city.trim(),
          target_count: targetCount,
          specialty: specialty.trim() || null,
          preferred_services: services,
        },
      });
      await api(`/research/projects/${project.id}/start`, { method: "POST" });
      router.push(`/research/${project.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start research");
      setSubmitting(false);
    }
  }

  return (
    <>
      <PageHeader
        title="New research"
        description="The research agent finds real dental clinics, studies their public websites, and drafts outreach for you to review."
      />
      <Card className="max-w-2xl">
        <form onSubmit={onSubmit} className="space-y-5">
          <ErrorBanner message={error} />
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="country" className="mb-1 block text-sm font-medium">
                Country
              </label>
              <input id="country" required maxLength={100} value={country} onChange={(e) => setCountry(e.target.value)} className={inputClass} />
            </div>
            <div>
              <label htmlFor="city" className="mb-1 block text-sm font-medium">
                City or target region
              </label>
              <input
                id="city"
                required
                maxLength={150}
                placeholder="e.g. London"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className={inputClass}
              />
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="target" className="mb-1 block text-sm font-medium">
                Number of clinics
              </label>
              <input
                id="target"
                type="number"
                min={1}
                max={100}
                required
                value={targetCount}
                onChange={(e) => setTargetCount(Number(e.target.value))}
                className={inputClass}
              />
              <p className="mt-1 text-xs text-muted">1–100. Each clinic takes several web searches and page reads.</p>
            </div>
            <div>
              <label htmlFor="specialty" className="mb-1 block text-sm font-medium">
                Dental specialty <span className="font-normal text-muted">(optional)</span>
              </label>
              <input
                id="specialty"
                maxLength={150}
                placeholder="e.g. Orthodontics"
                value={specialty}
                onChange={(e) => setSpecialty(e.target.value)}
                className={inputClass}
              />
            </div>
          </div>
          <fieldset>
            <legend className="mb-2 text-sm font-medium">
              Services to investigate <span className="font-normal text-muted">(optional)</span>
            </legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {SERVICE_NAMES.map((service) => (
                <label
                  key={service}
                  className="flex cursor-pointer items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm hover:bg-surface-muted"
                >
                  <input type="checkbox" checked={services.includes(service)} onChange={() => toggle(service)} className="accent-[var(--accent)]" />
                  {service}
                </label>
              ))}
            </div>
          </fieldset>
          <p className="rounded-lg bg-surface-muted px-3 py-2 text-xs text-muted">
            Only public business information is collected. Outreach is saved as drafts and is never sent automatically. Each run uses
            your Anthropic account and is capped by SESSION_BUDGET_USD.
          </p>
          <Button type="submit" loading={submitting}>
            Start research
          </Button>
        </form>
      </Card>
    </>
  );
}
