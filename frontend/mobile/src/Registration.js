import React, { useState } from 'react';
import { Modal, Pressable, StyleSheet, Text, View } from 'react-native';
import Ionicons from '@expo/vector-icons/Ionicons';
import { colors, controls, PlateNumber, VnsInput } from './ui';

const OTHER = 'Other / not listed';
const steps = ['Vehicle details', 'Choose a plan', 'Review registration'];
export const inr = (value) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(Number(value));

function SelectName({ label, values, selected, onSelect, custom, setCustom, disabled }) {
  const [query, search] = useState('');
  const [open, toggle] = useState(false);
  const [focused, setFocused] = useState(false);
  const [focusedOption, setFocusedOption] = useState(null);
  const filtered = values.filter((value) =>
    value.toLowerCase().includes(query.trim().toLowerCase()),
  );
  return (
    <View style={s.field}>
      <Text style={s.label}>{label}</Text>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={'Select ' + label}
        accessibilityState={{ expanded: open }}
        disabled={disabled}
        onPress={() => toggle(!open)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        style={[controls.input, s.selector, focused && controls.focused]}
      >
        <Text style={s.optionText}>{selected || 'Choose ' + label.toLowerCase()}</Text>
        <Ionicons
          name={open ? 'chevron-up-outline' : 'chevron-down-outline'}
          size={18}
          color={colors.accent}
        />
      </Pressable>
      {open && (
        <View style={s.list}>
          <VnsInput
            accessibilityLabel={'Search ' + label}
            value={query}
            placeholder={'Search ' + label.toLowerCase()}
            onChangeText={search}
          />
          {!filtered.length && <Text style={s.label}>No matching {label.toLowerCase()}s</Text>}
          {[...filtered, OTHER].map((value) => (
            <Pressable
              key={value}
              accessibilityRole="button"
              disabled={disabled}
              onFocus={() => setFocusedOption(value)}
              onBlur={() => setFocusedOption(null)}
              style={({ pressed }) => [
                s.option,
                pressed && s.hover,
                focusedOption === value && controls.focused,
              ]}
              onPress={() => {
                onSelect(value);
                search('');
                toggle(false);
              }}
            >
              <Text style={s.optionText}>{value}</Text>
            </Pressable>
          ))}
        </View>
      )}
      {selected === OTHER && (
        <VnsInput
          accessibilityLabel={'Enter ' + label}
          placeholder={'Enter ' + label.toLowerCase()}
          maxLength={80}
          value={custom}
          onChangeText={setCustom}
        />
      )}
    </View>
  );
}

export default function Registration({
  catalog,
  plans,
  Scanner,
  call,
  api,
  reloadPlans,
  act,
  busy,
  done,
  cancel,
}) {
  const [step, go] = useState(1),
    [scanning, scan] = useState(false);
  const [plate, number] = useState(''),
    [brand, setBrand] = useState(''),
    [model, setModel] = useState('');
  const [customBrand, writeBrand] = useState(''),
    [customModel, writeModel] = useState('');
  const [plan, choose] = useState(null);
  const [focusedPlan, setFocusedPlan] = useState(null);
  const make = brand === OTHER ? customBrand.trim() : brand,
    name = model === OTHER ? customModel.trim() : model;
  const clean = plate.replace(/[\s-]/g, '').toUpperCase();
  const validPlate = /^(?=.*[A-Z])(?=.*[0-9])[A-Z0-9]{4,15}$/.test(clean);

  async function registerVehicle() {
    let result;
    try {
      result = await api('/vehicles', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          plate_number: clean,
          brand_name: make,
          model_name: name,
          custom_vehicle: brand === OTHER || model === OTHER,
          plan_id: plan.plan_id,
          reviewed_price: plan.price,
        }),
      });
    } catch (error) {
      if (/plan/i.test(error.message)) {
        await reloadPlans();
        choose(null);
        go(2);
      }
      throw error;
    }
    await done(result);
  }

  return (
    <View style={s.form}>
      {scanning && (
        <Modal visible animationType="none" onRequestClose={() => scan(false)}>
          <Scanner
            call={call}
            back={() => scan(false)}
            onPlateSelected={(value) => {
              number(value);
              scan(false);
            }}
          />
        </Modal>
      )}
      <View style={s.heading}>
        <Text style={s.label}>
          Step {step} of {steps.length}
        </Text>
        <Text accessibilityRole="header" style={s.title}>
          {steps[step - 1]}
        </Text>
      </View>
      {step === 1 && (
        <>
          <View style={s.field}>
            <Text style={s.label}>Registration number</Text>
            <VnsInput
              accessibilityLabel="Registration number"
              value={plate}
              placeholder="MH 05 AZ 0425"
              onChangeText={number}
              autoCapitalize="characters"
              autoCorrect={false}
              editable={!busy}
            />
            {act('Scan a plate', () => scan(true), 'text', false, 'camera-outline')}
          </View>
          <SelectName
            label="Brand"
            values={Object.keys(catalog)}
            selected={brand}
            onSelect={(value) => {
              setBrand(value);
              setModel('');
              writeBrand('');
              writeModel('');
            }}
            custom={customBrand}
            setCustom={(value) => {
              writeBrand(value);
              setModel('');
              writeModel('');
            }}
            disabled={busy}
          />
          {!!make && (
            <SelectName
              key={brand}
              label="Model"
              values={catalog[brand] || []}
              selected={model}
              onSelect={(value) => {
                setModel(value);
                writeModel('');
              }}
              custom={customModel}
              setCustom={writeModel}
              disabled={busy}
            />
          )}
        </>
      )}
      {step === 2 && (
        <>
          {plans.length === 1 && (
            <Text style={s.label}>{plans[0].plan_name} is the only active plan.</Text>
          )}
          {!plans.length && <Text style={s.label}>No plans are currently available.</Text>}
          <View style={s.list}>
            {plans.map((item) => {
              const selected = item.plan_id === plan?.plan_id;
              const label = item.plan_name + ' ' + inr(item.price);
              return (
                <Pressable
                  key={item.plan_id}
                  accessibilityRole="button"
                  accessibilityLabel={label}
                  accessibilityState={{ selected }}
                  disabled={busy}
                  onPress={() => choose(item)}
                  onFocus={() => setFocusedPlan(item.plan_id)}
                  onBlur={() => setFocusedPlan(null)}
                  style={[
                    s.plan,
                    selected && s.selected,
                    focusedPlan === item.plan_id && controls.focused,
                  ]}
                >
                  <Ionicons
                    name={selected ? 'radio-button-on-outline' : 'radio-button-off-outline'}
                    size={20}
                    color={colors.accent}
                  />
                  <View style={s.planCopy}>
                    <View style={s.planLine}>
                      <Text style={s.optionText}>{item.plan_name}</Text>
                      <Text style={s.optionText}>{inr(item.price)}</Text>
                    </View>
                    {!!item.description && <Text style={s.label}>{item.description}</Text>}
                  </View>
                </Pressable>
              );
            })}
          </View>
        </>
      )}
      {step === 3 && (
        <View style={s.review}>
          <PlateNumber value={clean} />
          <Text style={s.optionText}>
            {make} {name}
          </Text>
          <Text style={s.optionText}>
            {plan.plan_name} {inr(plan.price)}
          </Text>
          {!!plan.description && <Text style={s.label}>{plan.description}</Text>}
          <Text style={s.label}>
            {Number(plan.price) > 0
              ? 'Continue to payment from Garage once registered.'
              : 'An administrator will review your ownership claim.'}
          </Text>
        </View>
      )}
      <View style={s.footer}>
        {act(
          step === 1 ? 'Back to garage' : 'Back',
          () => (step === 1 ? cancel() : go(step - 1)),
          'text',
          false,
          'arrow-back-outline',
        )}
        {step === 1 && act('Choose a plan', () => go(2), false, !make || !name || !validPlate)}
        {step === 2 && act('Review registration', () => go(3), false, !plan)}
        {step === 3 && act('Confirm registration', registerVehicle)}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  form: { gap: 20 },
  heading: { gap: 4 },
  title: { color: colors.ink, fontSize: 22, fontWeight: '600' },
  field: { gap: 6 },
  label: { color: colors.muted, fontSize: 14, lineHeight: 20 },
  selector: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  list: { gap: 8 },
  option: {
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: 12,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  optionText: { color: colors.ink, fontSize: 15, lineHeight: 21, flexShrink: 1 },
  hover: { backgroundColor: colors.mutedSurface },
  plan: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    minHeight: 56,
    padding: 12,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: colors.controlBorder,
  },
  selected: { borderColor: colors.accent, backgroundColor: colors.accentSurface },
  planCopy: { flex: 1, gap: 4 },
  planLine: { flexDirection: 'row', justifyContent: 'space-between', gap: 12 },
  review: { padding: 16, backgroundColor: colors.mutedSurface, borderRadius: 8, gap: 8 },
  footer: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    flexWrap: 'wrap',
    gap: 8,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    paddingTop: 12,
  },
});
