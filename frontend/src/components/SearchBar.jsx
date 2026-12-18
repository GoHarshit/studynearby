import { useState } from "react";
export default function SearchBar({ onSearch }) {
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  return (
    <form
      className="searchbar"
      onSubmit={(e) => {
        e.preventDefault();
        onSearch({ search, category });
      }}
    >
      <input
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        placeholder="Search assignments, topics…"
      />
      <select value={category} onChange={(e) => setCategory(e.target.value)}>
        <option value="">All categories</option>
        <option>School project</option>
        <option>Drawing & craft</option>
        <option>Holiday homework</option>
        <option>Maths guidance</option>
        <option>Science guidance</option>
        <option>Other learning support</option>
      </select>
      <button className="btn">Search</button>
    </form>
  );
}
