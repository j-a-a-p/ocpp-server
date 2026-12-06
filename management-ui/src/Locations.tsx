import { useCallback, useEffect, useMemo, useState } from "react";
import { App, Button, Card, DatePicker, Flex, Form, Input, Modal, Popconfirm, Table, Tag, Tooltip, Typography } from "antd";
import { DeleteOutlined, EditOutlined, EnvironmentOutlined, MailOutlined, PlusOutlined, SendOutlined } from "@ant-design/icons";
import dayjs, { type Dayjs } from "dayjs";
import { createHousehold, sendInvitation } from "./services/householdService";
import {
  createLocation,
  deleteLocation,
  getLocations,
  updateLocation,
  type Invitation,
  type Location,
  type LocationFields,
} from "./services/locationService";
import { formatInteger } from "./utils/format";
import { locationPlace, previewLabel } from "./utils/location";

const { Text } = Typography;

interface LocationValues {
  street_name?: string;
  house_number?: string;
  house_number_suffix?: string;
  zip_code?: string;
  city?: string;
  description?: string;
}

interface InviteValues {
  full_name: string;
  email: string;
  start_date: Dayjs;
}

const DATE_FORMAT = "YYYY-MM-DD";

const invitationTags: Record<Invitation, { color?: string; label: string }> = {
  active: { color: "success", label: "Active" },
  invited: { color: "processing", label: "Invited" },
  expired: { color: "error", label: "Invitation expired" },
  not_invited: { label: "Not invited" },
};

const filled = (value: string | undefined) => (value ?? "").trim() !== "";

/** The empty fields are sent as nothing. The parts that need a street or a number are only sent when they have one. */
const toFields = (values: LocationValues): LocationFields => {
  const clean = (value: string | undefined) => (filled(value) ? value!.trim() : null);
  const hasStreet = filled(values.street_name);
  const hasNumber = hasStreet && filled(values.house_number);
  return {
    street_name: clean(values.street_name),
    house_number: hasStreet ? clean(values.house_number) : null,
    house_number_suffix: hasNumber ? clean(values.house_number_suffix) : null,
    zip_code: hasStreet ? clean(values.zip_code) : null,
    city: hasStreet ? clean(values.city) : null,
    description: clean(values.description),
  };
};

const NEEDS_STREET_OR_DESCRIPTION = "Enter a street name or a description";

const Locations: React.FC = () => {
  const { message } = App.useApp();
  const [locations, setLocations] = useState<Location[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");

  // The location in the dialog: null for a new one. `open` tells whether the dialog is there.
  const [editing, setEditing] = useState<Location | null>(null);
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [removingId, setRemovingId] = useState<number | null>(null);
  const [form] = Form.useForm<LocationValues>();

  // The location that gets its first invitation, and the one whose invitation is being sent again.
  const [inviting, setInviting] = useState<Location | null>(null);
  const [sendingInvite, setSendingInvite] = useState(false);
  const [reinvitingId, setReinvitingId] = useState<number | null>(null);
  const [inviteForm] = Form.useForm<InviteValues>();

  const street = Form.useWatch("street_name", form);
  const houseNumber = Form.useWatch("house_number", form);
  const description = Form.useWatch("description", form);
  const suffix = Form.useWatch("house_number_suffix", form);

  const load = useCallback(async () => {
    try {
      setLocations(await getLocations());
    } catch (error) {
      console.error("Failed to load locations:", error);
      message.error("Failed to load locations.");
    } finally {
      setLoading(false);
    }
  }, [message]);

  useEffect(() => {
    load();
  }, [load]);

  const shown = useMemo(() => {
    const words = search.toLowerCase().split(/\s+/).filter(Boolean);
    return locations.filter((location) => {
      const text = [location.label, locationPlace(location)].join(" ").toLowerCase();
      return words.every((word) => text.includes(word));
    });
  }, [locations, search]);

  const reportError = (error: unknown, fallback: string) =>
    message.error(error instanceof Error && error.message ? error.message : fallback);

  const openDialog = (location: Location | null) => {
    form.resetFields();
    if (location) {
      form.setFieldsValue({
        street_name: location.street_name ?? undefined,
        house_number: location.house_number ?? undefined,
        house_number_suffix: location.house_number_suffix ?? undefined,
        zip_code: location.zip_code ?? undefined,
        city: location.city ?? undefined,
        description: location.description ?? undefined,
      });
    }
    setEditing(location);
    setOpen(true);
  };

  const save = async () => {
    let values: LocationValues;
    try {
      values = await form.validateFields();
    } catch {
      return;
    }
    setSaving(true);
    try {
      if (editing) await updateLocation(editing.id, toFields(values));
      else await createLocation(toFields(values));
      message.success(editing ? "Location updated" : "Location added");
      setOpen(false);
      await load();
    } catch (error) {
      console.error("Error saving location:", error);
      reportError(error, "Failed to save the location.");
    } finally {
      setSaving(false);
    }
  };

  const remove = async (location: Location) => {
    setRemovingId(location.id);
    try {
      await deleteLocation(location.id);
      message.success("Location removed");
      await load();
    } catch (error) {
      console.error("Error removing location:", error);
      reportError(error, "Failed to remove the location.");
    } finally {
      setRemovingId(null);
    }
  };

  const openInvite = (location: Location) => {
    inviteForm.resetFields();
    inviteForm.setFieldsValue({ start_date: dayjs() });
    setInviting(location);
  };

  const sendFirstInvitation = async () => {
    if (!inviting) return;
    let values: InviteValues;
    try {
      values = await inviteForm.validateFields();
    } catch {
      return;
    }
    setSendingInvite(true);
    try {
      await createHousehold({
        full_name: values.full_name.trim(),
        email: values.email.trim(),
        location_id: inviting.id,
        start_date: values.start_date.format(DATE_FORMAT),
      });
      message.success(`Invitation sent to ${values.email.trim()}`);
      setInviting(null);
      await load();
    } catch (error) {
      console.error("Error inviting a resident:", error);
      reportError(error, "Failed to send the invitation.");
    } finally {
      setSendingInvite(false);
    }
  };

  const reinvite = async (location: Location) => {
    if (location.main_member_id === null) return;
    setReinvitingId(location.id);
    try {
      await sendInvitation(location.main_member_id);
      message.success(`Invitation sent to ${location.main_member_email}`);
      await load();
    } catch (error) {
      console.error("Error sending the invitation again:", error);
      reportError(error, "Failed to send the invitation.");
    } finally {
      setReinvitingId(null);
    }
  };

  const hasStreet = filled(street);
  const hasNumber = hasStreet && filled(houseNumber);
  const preview = previewLabel({ street_name: street, house_number: houseNumber, house_number_suffix: suffix, description });
  // One of the two is needed: the other field is checked again when the first one changes.
  const streetOrDescription = {
    validator: () =>
      filled(form.getFieldValue("street_name")) || filled(form.getFieldValue("description"))
        ? Promise.resolve()
        : Promise.reject(new Error(NEEDS_STREET_OR_DESCRIPTION)),
  };

  return (
    <Card
      title={`${formatInteger(shown.length)} ${shown.length === 1 ? "location" : "locations"}`}
      extra={
        <Flex align="center" gap={16} wrap>
          <Input.Search
            allowClear
            placeholder="Search location"
            aria-label="Search locations"
            onChange={(event) => setSearch(event.target.value)}
            style={{ width: 240 }}
          />
          <Button type="primary" icon={<PlusOutlined />} onClick={() => openDialog(null)}>
            Add location
          </Button>
        </Flex>
      }
      styles={{ body: { padding: 0 } }}
    >
      <Table<Location>
        rowKey="id"
        dataSource={shown}
        loading={loading}
        pagination={false}
        scroll={{ x: "max-content" }}
        columns={[
          {
            title: "Location",
            key: "location",
            render: (_: unknown, location) => (
              <Flex align="center" gap={12}>
                <EnvironmentOutlined style={{ fontSize: 18 }} />
                <Flex vertical>
                  <Text strong>{location.label}</Text>
                  {locationPlace(location) && (
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {locationPlace(location)}
                    </Text>
                  )}
                </Flex>
              </Flex>
            ),
          },
          {
            title: "Residents",
            key: "invitation",
            filters: Object.entries(invitationTags).map(([value, { label }]) => ({ text: label, value })),
            onFilter: (value, location) => location.invitation === value,
            render: (_: unknown, location) => (
              <Flex vertical gap={2} align="flex-start">
                <Tag color={invitationTags[location.invitation].color} style={{ margin: 0 }}>
                  {invitationTags[location.invitation].label}
                </Tag>
                {location.main_member_name && (
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {location.main_member_name}
                    {location.main_member_email ? ` · ${location.main_member_email}` : ""}
                  </Text>
                )}
              </Flex>
            ),
          },
          {
            title: "Households",
            dataIndex: "household_count",
            key: "household_count",
            align: "right",
            render: (count: number) => formatInteger(count),
          },
          {
            title: "",
            key: "action",
            align: "right",
            render: (_: unknown, location) => (
              <Flex gap={4} justify="flex-end">
                {location.invitation === "not_invited" && (
                  <Button type="text" icon={<MailOutlined />} aria-label={`Invite a resident to ${location.label}`} onClick={() => openInvite(location)}>
                    Invite
                  </Button>
                )}
                {location.invitation === "expired" && (
                  <Button
                    type="text"
                    icon={<SendOutlined />}
                    loading={reinvitingId === location.id}
                    aria-label={`Send the invitation again for ${location.label}`}
                    onClick={() => reinvite(location)}
                  >
                    Re-invite
                  </Button>
                )}
                <Button type="text" icon={<EditOutlined />} aria-label={`Edit ${location.label}`} onClick={() => openDialog(location)}>
                  Edit
                </Button>
                <Tooltip title={location.household_count > 0 ? "Households live or lived here, so it stays" : undefined}>
                  <Popconfirm
                    title={`Remove ${location.label}?`}
                    okText="Remove"
                    okButtonProps={{ danger: true }}
                    onConfirm={() => remove(location)}
                  >
                    <Button
                      type="text"
                      danger
                      icon={<DeleteOutlined />}
                      aria-label={`Remove ${location.label}`}
                      disabled={location.household_count > 0}
                      loading={removingId === location.id}
                    >
                      Remove
                    </Button>
                  </Popconfirm>
                </Tooltip>
              </Flex>
            ),
          },
        ]}
      />

      <Modal
        title={inviting ? `Invite a resident to ${inviting.label}` : "Invite a resident"}
        open={inviting !== null}
        onOk={sendFirstInvitation}
        okText="Send invitation"
        confirmLoading={sendingInvite}
        onCancel={() => setInviting(null)}
        forceRender
      >
        <Typography.Paragraph type="secondary">
          The main member receives invoices and updates, and gets an email link to activate their account. They can invite the other members of the household.
        </Typography.Paragraph>
        <Form form={inviteForm} name="invite-resident" layout="vertical">
          <Form.Item name="full_name" label="Main member" rules={[{ required: true, whitespace: true, message: "Please enter full name" }]}>
            <Input />
          </Form.Item>
          <Form.Item name="email" label="Email" rules={[{ required: true, type: "email", message: "Please enter a valid email" }]}>
            <Input />
          </Form.Item>
          <Form.Item name="start_date" label="Start date" rules={[{ required: true, message: "Please select a start date" }]}>
            <DatePicker style={{ width: "100%" }} format={DATE_FORMAT} allowClear={false} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editing ? `Edit ${editing.label}` : "Add location"}
        open={open}
        onOk={save}
        okText="Save"
        confirmLoading={saving}
        onCancel={() => setOpen(false)}
        forceRender
      >
        <Typography.Paragraph type="secondary">
          A location is an address, a description like &quot;Unit A&quot;, or both. Households are connected to a location.
        </Typography.Paragraph>
        <Form form={form} name="location" layout="vertical">
          <Form.Item
            name="street_name"
            label="Street name"
            dependencies={["description"]}
            rules={[streetOrDescription]}
          >
            <Input />
          </Form.Item>
          <Flex gap={12}>
            <Form.Item name="house_number" label="House number" style={{ flex: 1 }}>
              <Input disabled={!hasStreet} />
            </Form.Item>
            <Form.Item name="house_number_suffix" label="Suffix" style={{ flex: 1 }}>
              <Input disabled={!hasNumber} />
            </Form.Item>
          </Flex>
          <Flex gap={12}>
            <Form.Item name="zip_code" label="Zip code" style={{ flex: 1 }}>
              <Input disabled={!hasStreet} />
            </Form.Item>
            <Form.Item name="city" label="City" style={{ flex: 1 }}>
              <Input disabled={!hasStreet} />
            </Form.Item>
          </Flex>
          <Form.Item
            name="description"
            label="Description"
            dependencies={["street_name"]}
            rules={[streetOrDescription]}
            extra="Optional with an address, for example to tell apart the units at one address."
          >
            <Input />
          </Form.Item>
          <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
            Shown as: <Text strong>{preview || "-"}</Text>
          </Typography.Paragraph>
        </Form>
      </Modal>
    </Card>
  );
};

export default Locations;
