"use client";

import { useState } from "react";
import { Send, Loader2 } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { VoiceButton } from "@/components/VoiceButton";

interface QueryBarProps {
  onSubmit: (query: string) => void;
  loading: boolean;
}

export function QueryBar({ onSubmit, loading }: QueryBarProps) {
  const [value, setValue] = useState("");

  const submit = () => {
    const trimmed = value.trim();
    if (!trimmed || loading) return;
    onSubmit(trimmed);
  };

  return (
    <div className="flex gap-2 items-center w-full">
      <Input
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submit();
          }
        }}
        placeholder="Ask anything about your enterprise data... (e.g. 'Analyze Q3 sales in Asia and cross-reference with supply chain delays')"
        disabled={loading}
        className="flex-1 h-12 text-base"
      />
      <VoiceButton
        onTranscript={(text) => setValue(text)}
        disabled={loading}
      />
      <Button
        onClick={submit}
        disabled={loading || !value.trim()}
        size="icon"
        className="h-10 w-10"
        title="Submit query"
      >
        {loading ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : (
          <Send className="h-4 w-4" />
        )}
      </Button>
    </div>
  );
}
