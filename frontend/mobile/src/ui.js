import React, { useState } from 'react';
import { Image, Platform, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import Ionicons from '@expo/vector-icons/Ionicons';
import jioLogo from '../assets/jio-logo.png';

export const colors = {
  background: '#f2f5fc',
  surface: '#ffffff',
  field: '#ffffff',
  mutedSurface: '#eef2fa',
  ink: '#111e38',
  muted: '#48566d',
  border: '#d8e0ef',
  controlBorder: '#7c8ba6',
  accent: '#0f3cc9',
  accentHover: '#0a2885',
  accentSurface: '#e5edff',
  white: '#ffffff',
  disabled: '#e6ebf6',
  danger: '#94372b',
  warning: '#69420d',
  warningSurface: '#f6e8cc',
  plateBlue: '#19447a',
};

export function VnsBrand() {
  return (
    <View style={controls.brandLine}>
      <Image
        source={jioLogo}
        style={controls.jioLogo}
        resizeMode="contain"
        accessibilityLabel="Jio"
      />
      <Text style={controls.brand}>VNS</Text>
      <Text style={controls.brandCaption}>Vehicle services</Text>
    </View>
  );
}

export const mono = Platform.select({
  ios: 'Menlo',
  android: 'monospace',
  default: 'Consolas, monospace',
});

export function VnsButton({
  label,
  onPress,
  disabled = false,
  variant = 'primary',
  icon = null,
  selected = undefined,
  accessibilityLabel = undefined,
  style = null,
}) {
  const [focused, setFocused] = useState(false);
  const [hovered, setHovered] = useState(false);
  const primary = variant === 'primary';
  const foreground = disabled
    ? colors.muted
    : primary
      ? colors.white
      : variant === 'danger'
        ? colors.danger
        : colors.accent;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityState={{ selected, disabled }}
      disabled={disabled}
      onPress={onPress}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      onHoverIn={() => setHovered(true)}
      onHoverOut={() => setHovered(false)}
      style={({ pressed }) => [
        controls.button,
        controls[variant],
        style,
        (pressed || hovered) && (primary ? controls.primaryPressed : controls.secondaryPressed),
        disabled && controls.disabled,
        focused && controls.focused,
      ]}
    >
      {!!icon && <Ionicons name={icon} size={18} color={foreground} />}
      <Text style={[controls.buttonText, { color: foreground }]}>{label}</Text>
    </Pressable>
  );
}

export function VnsInput(props) {
  const [focused, setFocused] = useState(false);
  return (
    <TextInput
      {...props}
      placeholderTextColor={colors.muted}
      selectionColor={colors.accent}
      style={[controls.input, props.style, focused && controls.inputFocus]}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
    />
  );
}

export function PlateNumber({ value }) {
  return (
    <View style={controls.plate}>
      <View style={controls.plateCountry}>
        <Text style={controls.plateCountryText}>IND</Text>
      </View>
      <Text style={controls.plateNumber} numberOfLines={1}>
        {value}
      </Text>
    </View>
  );
}

export const controls = StyleSheet.create({
  brandLine: { flexDirection: 'row', alignItems: 'center', gap: 10, flexShrink: 1 },
  jioLogo: { width: 40, height: 40 },
  brand: { color: colors.ink, fontSize: 20, fontWeight: '600', letterSpacing: 0.5 },
  brandCaption: { color: colors.muted, fontSize: 13, flexShrink: 1 },
  button: {
    minHeight: 48,
    paddingVertical: 10,
    paddingHorizontal: 18,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: 'transparent',
    alignItems: 'center',
    justifyContent: 'center',
    flexDirection: 'row',
    gap: 8,
  },
  buttonText: { fontSize: 15, fontWeight: '600', textAlign: 'center', flexShrink: 1 },
  primary: { backgroundColor: colors.accent },
  secondary: { backgroundColor: colors.surface, borderColor: colors.controlBorder },
  text: { alignSelf: 'flex-start', paddingHorizontal: 8 },
  danger: { backgroundColor: colors.surface, borderColor: colors.border },
  primaryPressed: { backgroundColor: colors.accentHover },
  secondaryPressed: { backgroundColor: colors.accentSurface },
  disabled: { backgroundColor: colors.disabled, borderColor: colors.disabled },
  focused: {
    outlineColor: colors.accent,
    outlineWidth: 2,
    outlineStyle: 'solid',
    outlineOffset: 2,
  },
  input: {
    minHeight: 48,
    paddingVertical: 10,
    paddingHorizontal: 12,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.controlBorder,
    backgroundColor: colors.field,
    fontSize: 16,
    color: colors.ink,
  },
  inputFocus: {
    borderColor: colors.accent,
    outlineColor: colors.accent,
    outlineWidth: 2,
    outlineStyle: 'solid',
    outlineOffset: 2,
  },
  plate: {
    alignSelf: 'flex-start',
    flexDirection: 'row',
    alignItems: 'stretch',
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 4,
    overflow: 'hidden',
    backgroundColor: colors.field,
  },
  plateCountry: {
    paddingHorizontal: 5,
    justifyContent: 'center',
    backgroundColor: colors.plateBlue,
  },
  plateCountryText: { color: colors.white, fontSize: 9, fontWeight: '600' },
  plateNumber: {
    fontFamily: mono,
    fontSize: 17,
    letterSpacing: 0.5,
    fontWeight: '600',
    color: colors.ink,
    paddingHorizontal: 8,
    paddingVertical: 5,
  },
});
