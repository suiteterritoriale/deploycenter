/**
 * The value of a single-choice Select of the UI kit, "" when cleared. Its
 * onChange event carries an untyped value.
 */
export const selectedValue = (value: unknown): string =>
  typeof value === "string" ? value : "";

/**
 * The values of a multiple-choice Select of the UI kit, [] when cleared.
 */
export const selectedValues = (value: unknown): string[] =>
  Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];

/**
 * The value of a Select restricted to the given choices, undefined when it is
 * none of them.
 */
export const selectedChoice = <T extends string>(
  value: unknown,
  choices: readonly T[]
): T | undefined => choices.find((choice) => choice === value);
