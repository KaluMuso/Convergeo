/** Routes shared by several customer journey stubs (not tied to one scenario). */
export const PUBLIC_AREAS_ROUTE = [
  "GET",
  /^\/public\/config\/areas$/,
  () => [
    200,
    {
      areas: [
        { slug: "lusaka", name: "Lusaka", zone: "B" },
        { slug: "kabulonga", name: "Kabulonga", zone: "A" },
      ],
    },
  ],
];