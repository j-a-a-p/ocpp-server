import { useCallback, useEffect, useMemo, useState } from "react";
import { App, Button, Card, DatePicker, Flex, Form, Input, Modal, Switch, Table, Tag, Tooltip, Typography } from "antd";
import { EditOutlined, HomeOutlined, PlusOutlined, UsergroupAddOutlined } from "@ant-design/icons";
import dayjs, { type Dayjs } from "dayjs";
import {
  addHouseholdMember,
  createHousehold,
  getHouseholds,
  updateHousehold,
  type Household,
  type ResidencyState,
} from "./services/householdService";
import LocationSelect from "./components/LocationSelect";
import { getLocations, type Location } from "./services/locationService";
import { parseUtc } from "./utils/dates";
import { locationPlace } from "./utils/location";
import { formatInteger } from "./utils/format";

const { Text } = Typography;

const DATE_FORMAT = "YYYY-MM-DD";
const formatDate = (value: string) => dayjs(value).format("D MMM YYYY");

const stateTags: Record<ResidencyState, { color: string; label: string }> = {
  active: { color: "success", label: "Active" },
  upcoming: { color: "processing", label: "Upcoming" },
  ended: { color: "default", label: "Ended" },
};

interface LocationValues {
  location_id: number;
}

interface EditValues extends LocationValues {
  start_date: Dayjs | null;
  end_date: Dayjs | null;
}

interface NewHouseholdValues extends LocationValues {
  full_name: string;
  email: string;
  start_date: Dayjs;
}

interface MemberValues {
  full_name: string;
  email: string;
}

const Households: React.FC = () => {
  const { message } = App.useApp();
  const [households, setHouseholds] = useState<Household[]>([]);
  const [locations, setLocations] = useState<Location[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [showEnded, setShowEnded] = useState(false);

  const [editing, setEditing] = useState<Household | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);
  const [editForm] = Form.useForm<EditValues>();

  const [creating, setCreating] = useState(false);
  const [savingNew, setSavingNew] = useState(false);
  const [newForm] = Form.useForm<NewHouseholdValues>();

  const [addingMemberTo, setAddingMemberTo] = useState<Household | null>(null);
  const [savingMember, setSavingMember] = useState(false);
  const [memberForm] = Form.useForm<MemberValues>();

  const load = useCallback(async () => {
    try {
      const [loadedHouseholds, loadedLocations] = await Promise.all([getHouseholds(), getLocations()]);
      setHouseholds(loadedHouseholds);
      setLocations(loadedLocations);
    } catch (error) {
      console.error("Failed to load households:", error);
      message.error("Failed to load households.");
    } finally {
      setLoading(false);
    }
  }, [message]);

  useEffect(() => {
    load();
  }, [load]);

  const endedCount = households.filter((household) => household.state === "ended").length;

  const shown = useMemo(() => {
    const words = search.toLowerCase().split(/\s+/).filter(Boolean);
    return households
      .filter((household) => showEnded || household.state !== "ended")
      .filter((household) => {
        const text = [
          household.location.label,
          locationPlace(household.location),
          ...household.members.flatMap((member) => [member.full_name, member.email]),
        ]
          .join(" ")
          .toLowerCase();
        return words.every((word) => text.includes(word));
      });
  }, [households, search, showEnded]);

  const reportError = (error: unknown, fallback: string) =>
    message.error(error instanceof Error && error.message ? error.message : fallback);

  const openEdit = (household: Household) => {
    editForm.setFieldsValue({
      location_id: household.location_id,
      start_date: household.start_date ? dayjs(household.start_date) : null,
      end_date: household.end_date ? dayjs(household.end_date) : null,
    });
    setEditing(household);
  };

  const saveEdit = async () => {
    if (!editing) return;
    let values: EditValues;
    try {
      values = await editForm.validateFields();
    } catch {
      return;
    }
    setSavingEdit(true);
    try {
      await updateHousehold(editing.id, {
        location_id: values.location_id,
        start_date: values.start_date ? values.start_date.format(DATE_FORMAT) : null,
        end_date: values.end_date ? values.end_date.format(DATE_FORMAT) : null,
      });
      message.success("Household updated");
      setEditing(null);
      await load();
    } catch (error) {
      console.error("Error saving household:", error);
      reportError(error, "Failed to save the household.");
    } finally {
      setSavingEdit(false);
    }
  };

  const openCreate = () => {
    newForm.resetFields();
    newForm.setFieldsValue({ start_date: dayjs() });
    setCreating(true);
  };

  const saveNew = async () => {
    let values: NewHouseholdValues;
    try {
      values = await newForm.validateFields();
    } catch {
      return;
    }
    setSavingNew(true);
    try {
      await createHousehold({
        full_name: values.full_name,
        email: values.email,
        location_id: values.location_id,
        start_date: values.start_date.format(DATE_FORMAT),
      });
      message.success("Household added, the main member is invited");
      setCreating(false);
      await load();
    } catch (error) {
      console.error("Error adding household:", error);
      reportError(error, "Failed to add the household.");
    } finally {
      setSavingNew(false);
    }
  };

  const openAddMember = (household: Household) => {
    memberForm.resetFields();
    setAddingMemberTo(household);
  };

  const saveMember = async () => {
    if (!addingMemberTo) return;
    let values: MemberValues;
    try {
      values = await memberForm.validateFields();
    } catch {
      return;
    }
    setSavingMember(true);
    try {
      await addHouseholdMember(addingMemberTo.id, values);
      message.success("Household member invited");
      setAddingMemberTo(null);
      await load();
    } catch (error) {
      console.error("Error adding household member:", error);
      reportError(error, "Failed to add household member.");
    } finally {
      setSavingMember(false);
    }
  };

  return (
    <Card
      title={`${formatInteger(shown.length)} ${shown.length === 1 ? "household" : "households"}`}
      extra={
        <Flex align="center" gap={16} wrap>
          <Input.Search
            allowClear
            placeholder="Search location or name"
            aria-label="Search households"
            onChange={(event) => setSearch(event.target.value)}
            style={{ width: 240 }}
          />
          {endedCount > 0 && (
            <Flex align="center" gap={8}>
              <Switch size="small" checked={showEnded} onChange={setShowEnded} aria-label="Show ended households" />
              <Text type="secondary" style={{ fontSize: 13 }}>
                Show ended households ({formatInteger(endedCount)})
              </Text>
            </Flex>
          )}
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            Add household
          </Button>
        </Flex>
      }
      styles={{ body: { padding: 0 } }}
    >
      <Table<Household>
        rowKey="id"
        dataSource={shown}
        loading={loading}
        pagination={false}
        scroll={{ x: "max-content" }}
        columns={[
          {
            title: "Location",
            key: "location",
            render: (_: unknown, household) => (
              <Flex align="center" gap={12} style={household.state === "ended" ? { opacity: 0.65 } : undefined}>
                <HomeOutlined style={{ fontSize: 18 }} />
                <Flex vertical>
                  <Text strong>{household.location.label}</Text>
                  {locationPlace(household.location) && (
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {locationPlace(household.location)}
                    </Text>
                  )}
                </Flex>
              </Flex>
            ),
          },
          {
            title: "Residency",
            key: "residency",
            render: (_: unknown, household) => (
              <Flex vertical gap={2} align="flex-start">
                <Tag color={stateTags[household.state].color} style={{ margin: 0 }}>
                  {stateTags[household.state].label}
                </Tag>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {household.start_date ? formatDate(household.start_date) : "No start date"}
                  {" – "}
                  {household.end_date ? formatDate(household.end_date) : "open"}
                </Text>
              </Flex>
            ),
          },
          {
            title: "Members",
            key: "members",
            render: (_: unknown, household) => (
              <Flex vertical gap={2}>
                {household.members.length === 0 && <Text type="secondary">No members</Text>}
                {household.members.map((member) => (
                  <Flex key={member.id} align="center" gap={6}>
                    <Text strong={member.is_main_member}>{member.full_name}</Text>
                    {member.is_main_member && <Tag color="cyan" style={{ margin: 0 }}>Main member</Tag>}
                    {member.status.toLowerCase() === "invited" && <Tag color="warning" style={{ margin: 0 }}>Invited</Tag>}
                  </Flex>
                ))}
              </Flex>
            ),
          },
          {
            title: "Last charge",
            key: "last_charge",
            render: (_: unknown, household) =>
              household.last_charged_at ? (
                <Flex vertical gap={2} align="flex-start">
                  {household.charging && (
                    <Tag color="success" style={{ margin: 0 }}>
                      Charging
                    </Tag>
                  )}
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {dayjs(parseUtc(household.last_charged_at)).format("D MMM YYYY")}
                  </Text>
                </Flex>
              ) : (
                <Text type="secondary">Never</Text>
              ),
          },
          {
            title: "",
            key: "action",
            align: "right",
            render: (_: unknown, household) => (
              <Flex gap={4} justify="flex-end">
                <Tooltip title={household.state === "ended" ? "The residency has ended" : undefined}>
                  <Button
                    type="text"
                    icon={<UsergroupAddOutlined />}
                    disabled={household.state === "ended"}
                    aria-label={`Add household member at ${household.location.label}`}
                    onClick={() => openAddMember(household)}
                  >
                    Add member
                  </Button>
                </Tooltip>
                <Button type="text" icon={<EditOutlined />} aria-label={`Edit ${household.location.label}`} onClick={() => openEdit(household)}>
                  Edit
                </Button>
              </Flex>
            ),
          },
        ]}
      />

      <Modal
        title={editing ? `Edit ${editing.location.label}` : "Edit household"}
        open={editing !== null}
        onOk={saveEdit}
        okText="Save"
        confirmLoading={savingEdit}
        onCancel={() => setEditing(null)}
        forceRender
      >
        <Form form={editForm} name="edit-household" layout="vertical">
          <Form.Item name="location_id" label="Location" rules={[{ required: true, message: "Please choose a location" }]}>
            <LocationSelect locations={locations} />
          </Form.Item>
          <Flex gap={12}>
            <Form.Item name="start_date" label="Start date" extra="Charging is possible from this day." style={{ flex: 1 }}>
              <DatePicker style={{ width: "100%" }} format={DATE_FORMAT} />
            </Form.Item>
            <Form.Item
              name="end_date"
              label="End date"
              extra="The last day. Leave empty while they stay."
              dependencies={["start_date"]}
              rules={[
                ({ getFieldValue }) => ({
                  validator: (_, end: Dayjs | null) => {
                    const start: Dayjs | null = getFieldValue("start_date");
                    return end && start && end.isBefore(start, "day")
                      ? Promise.reject(new Error("The end date cannot be before the start date"))
                      : Promise.resolve();
                  },
                }),
              ]}
              style={{ flex: 1 }}
            >
              <DatePicker style={{ width: "100%" }} format={DATE_FORMAT} allowClear />
            </Form.Item>
          </Flex>
          <Typography.Paragraph type="secondary">
            The residencies at one location cannot overlap. Changing the location moves all members of the household.
          </Typography.Paragraph>
        </Form>
      </Modal>

      <Modal
        title="Add household"
        open={creating}
        onOk={saveNew}
        okText="Send invitation"
        confirmLoading={savingNew}
        onCancel={() => setCreating(false)}
        forceRender
      >
        <Typography.Paragraph type="secondary">
          The main member receives invoices and updates, and gets an email link to activate their account. They can invite the other members of the household.
        </Typography.Paragraph>
        <Form form={newForm} name="new-household" layout="vertical">
          <Form.Item name="full_name" label="Main member" rules={[{ required: true, whitespace: true, message: "Please enter full name" }]}>
            <Input />
          </Form.Item>
          <Form.Item name="email" label="Email" rules={[{ required: true, type: "email", message: "Please enter a valid email" }]}>
            <Input />
          </Form.Item>
          <Form.Item name="location_id" label="Location" rules={[{ required: true, message: "Please choose a location" }]}>
            <LocationSelect locations={locations} />
          </Form.Item>
          <Form.Item name="start_date" label="Start date" rules={[{ required: true, message: "Please select a start date" }]}>
            <DatePicker style={{ width: "100%" }} format={DATE_FORMAT} allowClear={false} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={addingMemberTo ? `Add household member at ${addingMemberTo.location.label}` : "Add household member"}
        open={addingMemberTo !== null}
        onOk={saveMember}
        okText="Send invitation"
        confirmLoading={savingMember}
        onCancel={() => setAddingMemberTo(null)}
        forceRender
      >
        <Typography.Paragraph type="secondary">
          They join this household and can charge with their own cards.
          {addingMemberTo?.members.find((member) => member.is_main_member)
            ? ` Invoices and updates still go to ${addingMemberTo.members.find((member) => member.is_main_member)!.full_name}.`
            : ""}
        </Typography.Paragraph>
        <Form form={memberForm} name="household-member" layout="vertical">
          <Form.Item name="full_name" label="Full name" rules={[{ required: true, whitespace: true, message: "Please enter full name" }]}>
            <Input />
          </Form.Item>
          <Form.Item name="email" label="Email" rules={[{ required: true, type: "email", message: "Please enter a valid email" }]}>
            <Input />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
};

export default Households;
