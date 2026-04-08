"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { DEPARTMENTS } from "@/lib/types";

interface FiltersBarProps {
  onFiltersChange: (filters: {
    search: string;
    department: string;
    dateFrom: string;
    dateTo: string;
  }) => void;
  initialDepartment?: string;
}

export function FiltersBar({
  onFiltersChange,
  initialDepartment = "",
}: FiltersBarProps) {
  const [search, setSearch] = useState("");
  const [department, setDepartment] = useState(initialDepartment);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const debounceRef = useRef<ReturnType<typeof setTimeout>>(null);

  const emitFilters = useCallback(
    (overrides?: Partial<{ search: string; department: string; dateFrom: string; dateTo: string }>) => {
      const filters = {
        search,
        department,
        dateFrom,
        dateTo,
        ...overrides,
      };
      onFiltersChange(filters);
    },
    [search, department, dateFrom, dateTo, onFiltersChange]
  );

  const handleSearchChange = (value: string) => {
    setSearch(value);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      emitFilters({ search: value });
    }, 300);
  };

  const handleDepartmentChange = (value: string) => {
    const dept = value === "all" ? "" : value;
    setDepartment(dept);
    emitFilters({ department: dept });
  };

  const handleDateFromChange = (value: string) => {
    setDateFrom(value);
    emitFilters({ dateFrom: value });
  };

  const handleDateToChange = (value: string) => {
    setDateTo(value);
    emitFilters({ dateTo: value });
  };

  const handleClear = () => {
    setSearch("");
    setDepartment(initialDepartment);
    setDateFrom("");
    setDateTo("");
    onFiltersChange({
      search: "",
      department: initialDepartment,
      dateFrom: "",
      dateTo: "",
    });
  };

  // Emit initial filters on mount
  useEffect(() => {
    emitFilters();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const hasFilters =
    search || (department && department !== initialDepartment) || dateFrom || dateTo;

  return (
    <div className="flex flex-wrap items-center gap-3">
      <div className="relative flex-1 min-w-[200px]">
        <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
        <Input
          placeholder="Buscar proveedor, factura, buzón..."
          value={search}
          onChange={(e) => handleSearchChange(e.target.value)}
          className="pl-9"
        />
      </div>

      {!initialDepartment && (
        <Select
          value={department || "all"}
          onValueChange={handleDepartmentChange}
        >
          <SelectTrigger className="w-[180px]">
            <SelectValue placeholder="Departamento" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">Todos</SelectItem>
            {DEPARTMENTS.map((dept) => (
              <SelectItem key={dept} value={dept}>
                {dept}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}

      <Input
        type="date"
        value={dateFrom}
        onChange={(e) => handleDateFromChange(e.target.value)}
        className="w-[160px]"
        placeholder="Desde"
      />

      <Input
        type="date"
        value={dateTo}
        onChange={(e) => handleDateToChange(e.target.value)}
        className="w-[160px]"
        placeholder="Hasta"
      />

      {hasFilters && (
        <Button variant="ghost" size="sm" onClick={handleClear}>
          <X className="mr-1 h-4 w-4" />
          Limpiar
        </Button>
      )}
    </div>
  );
}
